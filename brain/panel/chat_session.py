"""The chat terminal: live Claude Code sessions, as events.

The classic terminal is xterm over ttyd over tmux — a character grid, which
is the wrong medium for a phone. A grid cannot reflow, so at ~40 columns a
sentence breaks mid-word and a tool call spends twenty lines saying what a
chip could say in one. This module is the other half of the answer: the same
Claude Code, driven headlessly in ``stream-json`` mode, with its output
turned into a small list of typed events the panel can render as real DOM.

What it is NOT: a second brain. It is the same CLI, the same credential, the
same ``/config`` working directory and therefore the same
``/config/.claude/settings.local.json`` permissions as the Assist listener,
the Automation listener and the Findings fixer. There is one answer to "what
may Claude do here", not two.

Design notes worth keeping:

* **One process per open conversation, and a view attached to one of
  them.** Native Claude Code is one process per terminal tab; three open
  conversations are three processes, each answering on its own. This was a
  single ``ChatSession`` for a long time, and switching was a stop and a
  ``--resume`` — which is why picking another conversation mid-answer had
  to be refused with a 409 saying Claude was still responding. That refusal
  was honest for one process and is the wrong shape for the question: a
  ``SessionRegistry`` holds many ``ChatSession``s, ``attach`` changes which
  one the stream serves and which one ``send`` goes to, and the one left
  behind carries on answering into its own transcript and its own
  subscribers. The chat tab is still a *place* — two people opening the
  panel see the same attached conversation, the same way they would be
  looking at the same tmux.

* **The transcript is ours, not the CLI's.** Claude Code owns the real
  conversation (and resumes it by ``session_id``); we keep a normalised,
  capped copy so a reload can repaint the screen without asking the model
  anything. Losing it costs a scrollback, never context. One file per
  conversation now, named by the CLI's own session id — a single file was
  the shape of a single session, and two live sessions writing it would
  each hold half a scrollback.

* **Events are normalised at the boundary.** The CLI's stream-json shape is
  a moving target across versions; everything that knows about
  ``message.content[].type`` lives in ``_normalise`` and nothing downstream
  does. An event we do not recognise is dropped rather than rendered raw.

* **Stopping is two-stage.** A ``control_request`` interrupt is the polite
  way and is what a recent CLI supports; if the turn has not ended shortly
  after, the process is killed and respawned with ``--resume``. The context
  survives either way, because the CLI wrote it down.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import engine

import atomic_write
import chat_pictures
import conversations
import house_tools
import journal
import permission_mode
import settings_store
import textclip
import usage_store

log = logging.getLogger("brain.chat")

# Where the chat runs. /config so the project's settings.local.json (the
# permission set) and CLAUDE.md (the description of this house) both apply —
# the same working directory the listeners use.
WORK_DIR = os.environ.get("BRAIN_CHAT_WORKDIR", "/config")

# The transcripts we keep for repainting a reloaded page: one file per
# conversation, named by the CLI's own session id. Capped hard in events:
# this is a scrollback, and an unbounded one in a long-lived process is a
# leak with a friendly name — and capped in FILES, because /data is not an
# archive of every conversation ever opened (Claude Code's own store is).
TRANSCRIPT_DIR = os.environ.get("BRAIN_CHAT_TRANSCRIPT_DIR", "/data/chat")
# The single file this used to be. Read exactly once, when the directory is
# created, so an upgrade does not blank the pane somebody was reading.
TRANSCRIPT_FILE = os.environ.get(
    "BRAIN_CHAT_TRANSCRIPT", "/data/chat_transcript.json")
MAX_EVENTS = 600
MAX_TRANSCRIPTS = 40
# How many conversations WITHOUT a process the registry keeps. What a
# stopped entry buys is an instant switch back and the notice saying why its
# process went, which is worth a few hundred events of memory and nothing
# else. Live ones are not counted: they have no limit of their own.
MAX_TRACKED = 16

# Which conversation the view was attached to, so a restart comes back where
# it was. A dotfile rather than a `.json` so the transcript glob — which
# takes each file's stem as a session id — cannot mistake it for one.
ATTACHED_FILE = ".attached"

# How many CLI processes the chat may hold at once. Not a config.yaml
# option: it is a panel setting (``chat_max_sessions``), because it is the
# sort of number somebody changes while looking at the chat and not the
# sort that wants a restart. **None is the default and means no limit**:
# every conversation may be live and busy at once, and memory — not a
# count — is what puts an idle one to sleep (``MEM_FLOOR_MB`` below). A
# number is only ever a person's own choice.
DEFAULT_MAX_SESSIONS = None
MIN_SESSIONS = 1
MAX_SESSIONS = 32

# The memory floor that replaces a count. Below this much MemAvailable,
# opening another process first puts the least recently active IDLE ones to
# sleep (stopped, reopened with --resume on their next message) until the
# box is back above it. A busy one is never touched; with nothing idle the
# new one starts anyway and the log says memory is short.
MEM_FLOOR_MB = int(os.environ.get("BRAIN_CHAT_MEM_FLOOR_MB", "600") or 600)
MEMINFO = os.environ.get("BRAIN_MEMINFO", "/proc/meminfo")

# A session id becomes a filename, so it is checked rather than trusted —
# the resume route takes one off the wire. Claude Code's are UUIDs.
_SAFE_ID_RE = re.compile(r"[A-Za-z0-9._-]{1,120}")


def safe_id(session_id: str) -> bool:
    """Whether this id may be used as a transcript's filename."""
    return bool(session_id) and session_id not in (".", "..") \
        and bool(_SAFE_ID_RE.fullmatch(session_id))


def transcript_path(session_id: str):
    """Where one conversation's scrollback lives, or None for an id that
    has no business being a path.

    Two checks, and they are not redundant. ``safe_id`` is the rule: a
    session id is a UUID, and anything that is not one names no
    conversation the CLI could resume either, so it is refused rather than
    sanitised. The normalise-and-prefix check underneath is the same rule
    written where it can be followed — the ids reaching here come off the
    wire (``/api/chat/resume`` takes one from a request body), and a
    boolean regex test several call frames away is not something a person
    or a scanner can trace to the ``open()`` at the end of it. Anything
    that normalises to a path outside the transcript directory is not a
    transcript. It is spelled with ``os.path`` and a string prefix rather
    than with ``Path`` parts because that is the form a static analyser
    reads as a barrier, and a guard nothing can see is a guard somebody
    deletes.
    """
    if not safe_id(session_id):
        return None
    base = os.path.normpath(os.path.abspath(TRANSCRIPT_DIR))
    candidate = os.path.normpath(os.path.join(base, f"{session_id}.json"))
    if not candidate.startswith(base + os.sep):
        return None
    return Path(candidate)


def _migrate_legacy() -> None:
    """The one-file transcript, moved into the directory, exactly once.

    Guarded by the directory's own existence rather than a marker: creating
    it IS the migration, so a second pass has nothing to look at. The old
    file is left where it is — it is somebody's data, `backup_exclude`
    still names it, and re-reading it is impossible once the directory
    exists.
    """
    directory = Path(TRANSCRIPT_DIR)
    if directory.exists():
        return
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError:
        return
    try:
        data = json.loads(Path(TRANSCRIPT_FILE).read_text("utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(data, dict):
        return
    session_id = data.get("session_id")
    if not isinstance(session_id, str) or not safe_id(session_id):
        # A transcript with no id belongs to no conversation the CLI can
        # resume, so there is nothing to name its file after.
        return
    path = transcript_path(session_id)
    try:
        atomic_write.write_json(path, data)
        _write_attached(session_id)
    except OSError:
        # A migration that could not write costs one scrollback, and the
        # conversation itself is still Claude Code's to resume. The
        # directory exists either way, so this is not retried — a migration
        # that runs again every boot is a slower way to lose the same file.
        pass


def prune_transcripts(keep: int = MAX_TRANSCRIPTS) -> None:
    """Oldest scrollbacks out. The conversation itself is the CLI's."""
    try:
        files = sorted(Path(TRANSCRIPT_DIR).glob("*.json"),
                       key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return
    for path in files[keep:]:
        try:
            path.unlink()
        except OSError:
            # Another prune got there first; nothing more to do.
            pass


def _forget_transcript(session_id: str) -> None:
    """The scrollback of a conversation deleted for good."""
    path = transcript_path(session_id)
    if path is None:
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        # Still there: it goes with the oldest ones (`prune_transcripts`).
        pass


conversations.on_gone = _forget_transcript


def _write_attached(session_id: str | None) -> None:
    if not session_id:
        return
    try:
        atomic_write.write_text(
            Path(TRANSCRIPT_DIR) / ATTACHED_FILE, session_id + "\n")
    except OSError:
        # A lost pointer costs one restart landing on a fresh chat, which
        # is what it did before the pointer existed.
        pass


def _forget_attached() -> None:
    """Drop the pointer, so the next `attached()` opens a fresh chat.

    `_write_attached` refuses a falsy id — every other caller has one —
    so clearing it is a separate verb rather than an argument nothing
    else would ever pass.
    """
    try:
        (Path(TRANSCRIPT_DIR) / ATTACHED_FILE).unlink(missing_ok=True)
    except OSError:
        # A pointer that could not be dropped costs one restart landing
        # back on a conversation with no process, which is what it did
        # before this existed.
        pass


def _read_attached() -> str | None:
    try:
        value = (Path(TRANSCRIPT_DIR) / ATTACHED_FILE).read_text("utf-8").strip()
    except OSError:
        return None
    return value if safe_id(value) else None


def max_sessions() -> int | None:
    """The person's cap on live processes, or None for no limit.

    Anything that is not a number in range — absent, null, a hand-typed 0
    or 99 — is the default, which is no limit: memory is what puts an idle
    conversation to sleep, never a count nobody chose.
    """
    try:
        value = settings_store.load().get("chat_max_sessions")
    except (OSError, ValueError):
        return DEFAULT_MAX_SESSIONS
    if isinstance(value, int) and not isinstance(value, bool) \
            and MIN_SESSIONS <= value <= MAX_SESSIONS:
        return value
    return DEFAULT_MAX_SESSIONS


def mem_available_mb() -> int | None:
    """MemAvailable from ``/proc/meminfo`` in MB, or None when unreadable
    (which is "do not evict on memory", never "memory is short")."""
    try:
        with open(MEMINFO, encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


class SessionCapReached(RuntimeError):
    """Every live chat is mid-answer and the cap will not stretch.

    The one 409 left on a switch, and it is about the cap rather than about
    "Claude is still responding" — which is the refusal this whole change
    exists to remove. It names the count and the setting, because those are
    the two things that make it actionable.
    """

    def __init__(self, live: int, cap: int) -> None:
        super().__init__(
            f"all {live} open chats are still answering — brAIn keeps "
            f"{cap} of them alive at once (chat_max_sessions in Settings). "
            "Stop one, or wait for it to finish.")
        self.live = live
        self.cap = cap


# What a row says about itself, and what the composer says sending will do.
#
# Seven states and ONE function decides them (``SessionRegistry.row_state``),
# because the rail, the ⋯ dialog, the composer line and the resume route
# used to each derive their own — a live-but-quiet row was unmarked, an
# evicted one said nothing until you opened it, and a resume that fell back
# was a toast that vanished. The label is the pill; the hint is the sentence
# above the message box. ``paused_room``'s hint is formatted with the cap.
ROW_STATES: dict[str, dict] = {
    "live": {
        "label": "Live",
        "hint": "Ready"},
    "answering": {
        "label": "Answering…",
        "hint": "Claude is answering"},
    "needs_ok": {
        "label": "Needs your OK",
        "hint": "Claude is waiting for your approval"},
    "paused": {
        # No pill and no sentence: a conversation with no process is the
        # ordinary case and is not news. Sending is what picks it back up,
        # and a line above the box saying so (with a "Resume now" beside
        # it) was a control for something the Send button already does.
        "label": "",
        "hint": ""},
    "paused_room": {
        "label": "Paused to make room",
        "hint": "brAIn keeps {cap} chats running at once. Sending picks this "
                "one back up and pauses the quietest"},
    "context_lost": {
        "label": "Context lost",
        "hint": "Claude Code no longer has this conversation. You can read "
                "it; a new message starts fresh from here"},
    "record": {
        "label": "Record",
        "hint": "A card run, shown to be read. It cannot be continued"},
}

def _clean_meta(meta: object) -> dict:
    """The keys a transcript's `meta` may carry, and nothing else: it is
    read back off disk, and a stray key there is a stray key in every
    listing."""
    if not isinstance(meta, dict):
        return {}
    out = {}
    if isinstance(meta.get("evicted_at"), (int, float)):
        out["evicted_at"] = float(meta["evicted_at"])
    if meta.get("context_lost") is True:
        out["context_lost"] = True
        lost_from = meta.get("lost_from")
        if isinstance(lost_from, str) and safe_id(lost_from):
            out["lost_from"] = lost_from
    # Which finding the conversation is about — the Discuss route's subject.
    # Kept with the transcript because it decides more than the buttons on
    # a resolution card: a discussion's acting tools ask first
    # (`DISCUSS_ASK`), and a conversation reopened after a restart that
    # forgot what it was about would come back with them pre-approved.
    ts = meta.get("finding_ts")
    if isinstance(ts, int) and not isinstance(ts, bool) and ts > 0:
        out["finding_ts"] = ts
    if meta.get("answering") is True:
        out["answering"] = True
    return out


def _kept(session_id: str) -> dict:
    """A conversation's transcript as it was kept. Every way of failing
    answers "nothing kept", which is what a fresh one has."""
    path = transcript_path(session_id or "")
    if path is None:
        return {}
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def typed_messages(session_id: str) -> list[dict]:
    """The messages somebody typed here, oldest first: those the page sent
    (`ChatSession.send`), which say who and on which day (``by``, ``on``). An
    opener brAIn wrote, and a turn only Claude Code's own file has, do not."""
    events = _kept(session_id).get("events")
    return [e for e in (events if isinstance(events, list) else [])
            if isinstance(e, dict) and e.get("type") == "user"
            and e.get("by") and e.get("on")]


def row_state_payload(state: str, cap: int | None = None) -> dict:
    """``{state, label, hint}`` for one of ``ROW_STATES``."""
    spec = ROW_STATES.get(state) or ROW_STATES["paused"]
    state = state if state in ROW_STATES else "paused"
    cap = cap if cap is not None else max_sessions()
    hint = spec["hint"]
    if state == "paused_room" and cap is None:
        # No count to name: with no limit set, only memory pauses one.
        hint = PAUSED_FOR_MEMORY
    return {"state": state, "label": spec["label"],
            "hint": hint.format(cap=cap)}


# Said where an answer was cut off by brAIn itself going down.
CUT_OFF = ("brAIn restarted while Claude was answering. Send a message to "
           "carry on.")

PAUSED_FOR_MEMORY = ("brAIn put this one to sleep while memory was short. "
                     "Sending picks it back up")


# Published context windows. Used ONLY to turn a token count into a
# percentage — an unknown model reports its tokens and no percentage, rather
# than a percentage of a window we guessed at.
#
# **The window is a property of the model version, not of the family.** It
# used to be a substring table where every Opus and every Sonnet was 200K,
# which was true when it was written and is now wrong for every model the
# add-on actually runs: Opus and Sonnet went to 1M at 4.6, so a real
# conversation routinely reported "600k / 200k context · 300%". A family
# name alone cannot answer this question, so the version is parsed too and a
# model whose version we cannot read reports no window at all.
WINDOW_1M = 1_000_000
WINDOW_200K = 200_000

# Families whose window depends on the version, and the version at which
# they went to 1M. Haiku went later than the others.
LONG_CONTEXT_FAMILIES = ("opus", "sonnet", "fable", "mythos", "haiku")
LONG_CONTEXT_SINCE = (4, 6)
LONG_CONTEXT_SINCE_HAIKU = (5, 0)

# What the CLI itself says a model's window is (`modelUsage` on a turn's
# result), by model id. It outranks the table: the table is only the answer
# before the first turn, and for a CLI that does not say.
_CLI_WINDOWS: dict[str, int] = {}


def note_cli_window(model: str, usage: object) -> None:
    """Keep the window a `result` event reports for the chat's own model."""
    row = usage.get(model) if isinstance(usage, dict) and model else None
    window = row.get("contextWindow") if isinstance(row, dict) else None
    if isinstance(window, int) and window > 0:
        _CLI_WINDOWS[model] = window


_FAMILIES = "opus|sonnet|haiku|fable|mythos"
# Two orders exist in the wild and both have to parse: `claude-opus-4-8`,
# `claude-sonnet-5`, `claude-haiku-4-5-20251001` put the version *after* the
# family; the 3.x ids (`claude-3-5-sonnet-20241022`) put it before. The minor
# is capped at two digits and followed by a non-digit so a trailing date
# stamp (`claude-opus-4-20250514`) reads as version 4, not version 4.20250514.
_VER_AFTER = re.compile(rf"({_FAMILIES})-?(\d{{1,2}})(?:[-.](\d{{1,2}})(?![0-9]))?")
_VER_BEFORE = re.compile(rf"(\d{{1,2}})(?:[-.](\d{{1,2}}))?-({_FAMILIES})")

# Escape hatch for a model that ships before this table learns about it: set
# it and the panel uses that number for every model. Not a config option —
# the right answer is a code change, and this exists so nobody is stuck
# waiting for one.
WINDOW_OVERRIDE = int(os.environ.get("BRAIN_CONTEXT_WINDOW", "0") or 0)


def model_version(model: str) -> tuple[int, int] | None:
    """(major, minor) parsed out of a resolved model id, or None."""
    lowered = (model or "").lower()
    match = _VER_BEFORE.search(lowered)
    if match:
        return int(match.group(1)), int(match.group(2) or 0)
    match = _VER_AFTER.search(lowered)
    if match:
        return int(match.group(2)), int(match.group(3) or 0)
    return None


def pretty_model(model: str) -> str:
    """`claude-haiku-4-5-20251001` → `Claude Haiku 4.5`.

    Derived here rather than in the panel because the version has to be
    parsed to do it, and that parser already exists for the context window.
    A second copy in JavaScript is a second answer waiting to drift from
    this one, and it did: it read `claude-haiku-4-5` as "Claude Haiku 4"
    and `claude-3-5-sonnet-20241022` as "Claude Sonnet 2" (the date's
    leading digits, taken for a version). The label under the composer is
    the only confirmation a model pick landed, so two models of one family
    printing the same name reads exactly like a picker that does nothing.

    A family we cannot find returns the id verbatim — a made-up pretty name
    for a model id we do not recognise is worse than the id.
    """
    lowered = (model or "").strip().lower()
    family = next((f for f in _FAMILIES.split("|") if f in lowered), "")
    if not family:
        return (model or "").strip()
    version = model_version(lowered)
    name = f"Claude {family.capitalize()}"
    if version is None:
        # A bare tier alias (`opus`) — no version to print, and it is the
        # honest answer: the alias is whatever the account resolves it to.
        return name
    major, minor = version
    return f"{name} {major}.{minor}" if minor else f"{name} {major}"


def context_window(model: str) -> int:
    """The context window for a resolved model id, or 0 if we don't know."""
    if WINDOW_OVERRIDE > 0:
        return WINDOW_OVERRIDE
    if model in _CLI_WINDOWS:
        return _CLI_WINDOWS[model]
    lowered = (model or "").lower()
    if not any(family in lowered for family in LONG_CONTEXT_FAMILIES):
        return 0
    version = model_version(lowered)
    if version is None:
        # A family we know and a version we cannot read is still a guess, and
        # the two candidate answers are 5× apart.
        return 0
    since = LONG_CONTEXT_SINCE_HAIKU if "haiku" in lowered \
        else LONG_CONTEXT_SINCE
    return WINDOW_1M if version >= since else WINDOW_200K

# A single tool result can be a whole file. The panel shows a preview and
# offers the rest on request, so what we keep is bounded too.
MAX_RESULT_CHARS = 4000
MAX_TEXT_CHARS = 60000

# No turn cap by default. In stream-json mode a cap spans the life of the
# process rather than one exchange, so it was never a per-answer budget —
# and a person is in front of this face, which is the runaway guard: they
# can press Stop. BRAIN_CHAT_MAX_TURNS is an opt-in for somebody who wants
# one anyway; 0 (or unset) passes no flag at all.
MAX_TURNS = int(os.environ.get("BRAIN_CHAT_MAX_TURNS", "0") or 0)

# How long to wait for a polite interrupt before killing the process.
INTERRUPT_GRACE = 5.0

# How long a freshly spawned CLI gets to say its first word before we stop
# watching. The CLI announces itself (system/init) within a couple of
# seconds; a process that DIES inside this window died on startup — which
# with `--resume` on the argv almost always means the conversation is gone
# from the CLI's store (pruned by cleanupPeriodDays, or written by an
# incompatible version). A slow start that merely outlives the window is
# treated as fine, exactly as it was before the window existed.
START_GRACE = float(os.environ.get("BRAIN_CHAT_START_GRACE", "10"))

# How long an approval card may sit unanswered before the call is declined
# on the person's behalf. The interactive CLI waits forever, but a TTY has
# somebody in front of it by definition — a chat tab may have been closed
# mid-turn, and a turn that can never end is worse than a denial that says
# who made it and why.
PERMISSION_TIMEOUT = float(os.environ.get("BRAIN_CHAT_PERMISSION_TIMEOUT", "600"))

# ---------------------------------------------------------------------------
# What a chat process is told before anybody types, and what it must ask
# ---------------------------------------------------------------------------
#
# The chat used to start as Claude Code's own software-engineering prompt
# plus whatever `/config/CLAUDE.md` said at boot — nothing about being this
# house's brAIn, nothing about what it was already worried about, and no
# memory fetched for the message in front of it. Three things fix that and
# all three ride the argv, because the argv is the only thing a spawn
# carries.
#
# **A short appended system prompt** (`PROMPT_PROVIDER`, set by the server,
# which is the half that can read the stores). It is composed at SPAWN and
# a current CLI records it once per conversation and replays it on every
# resume, so what it says about the house is labelled as of the start; the
# per-message half is the hook below.
#
# **A `UserPromptSubmit` hook** (`CONTEXT_HOOK`) that asks the panel for the
# facts relevant to the message being sent and hands them to the turn as
# context. It is defined ONCE, in `conversation_settings`, which both faces
# of Ask read: the chat puts it in its own `--settings`, and the panel
# writes it for the terminal (`server.TERMINAL_SETTINGS_FILE`, which
# brain-terminal-start passes as `--settings`) — so a message typed in the
# terminal is handed the same facts as the same message in the chat. It is
# NOT in the project settings file: that is read by voice and the listeners
# too, and a synchronous hook on every voice turn is latency somebody can
# hear. It is only named when the script exists, because Python answers a
# missing file with exit 2 and **exit 2 from this hook blocks the prompt** —
# a dev checkout with no `/opt/scripts` would otherwise refuse every message.
#
# **A discussion asks before it acts** (`DISCUSS_ASK`). The Discuss button
# said "without changing anything" and only a sentence in the prompt held
# that, while the project's allow-list pre-approved every Home Assistant
# call, the shell and the file editor. A conversation about a finding gets
# `permissions.ask` for every acting tool — an ask rule outranks an allow
# rule in the CLI's own evaluation (deny, then ask, then allow) — so a
# change there is an approval card a person presses, and the way the model
# is told to make one is a `plan` resolution, which is the plan → Apply →
# Undo path the card already has.
CONTEXT_HOOK = os.environ.get("BRAIN_CHAT_CONTEXT_HOOK",
                              "/opt/scripts/brain-chat-context.py")
# Seconds. The hook's own budget is far smaller (it gives up on the panel
# well inside this); this is the CLI's ceiling on a hook that hung.
CONTEXT_HOOK_TIMEOUT = 5



# The grant `search_conversations` asks for (the MCP server's
# `CONVERSATIONS_GRANT`): set only on the panel's own chat processes for the
# person at the panel (`ChatRegistry._adopt` → `_spawn`) and by
# brain-terminal-start for the terminal. The channel alone is not enough:
# `chat` also marks a phone reply, a Morph conversation task and a task
# widened by "act without asking", none of which is the person whose
# conversations they are. Never in `engine._claude_env()`, so no run the
# panel or a listener starts inherits it.
CONVERSATIONS_GRANT = "BRAIN_CONVERSATIONS"
# And the secret that goes with it, because the panel's own routes that
# read conversations (`server._conversations_gate`) answer anything on
# loopback, and a run with a shell can ask them (driving one is the page's
# alone, `server._drive_gate`): a key made fresh each time
# the panel starts, held in memory, written root-only for
# brain-terminal-start and the voice pool (root, both), and handed in the
# environment beside the grant — never on a command line, which `ps` shows
# every user. The MCP server and the context hook send it as the header.
CONVERSATIONS_KEY_ENV = "BRAIN_CONVERSATIONS_KEY"
CONVERSATIONS_KEY_HEADER = "X-Brain-Conversations"
CONVERSATIONS_KEY_FILE = os.environ.get("BRAIN_CONVERSATIONS_KEY_FILE",
                                        "/run/brain-conversations.key")
_CONVERSATIONS_KEY: list[str] = []


def conversations_key() -> str:
    """This panel's key (`CONVERSATIONS_KEY_ENV`), made on first use. A
    file that cannot be written costs the terminal and voice their search,
    never the chat's, which is handed the key from memory."""
    if not _CONVERSATIONS_KEY:
        key = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")
        try:
            atomic_write.write_text(CONVERSATIONS_KEY_FILE, key + "\n",
                                    mode=0o600)
        except OSError as exc:
            log.warning("conversations key not written (%s): the terminal "
                        "and voice cannot search past conversations", exc)
        _CONVERSATIONS_KEY.append(key)
    return _CONVERSATIONS_KEY[0]


def conversation_settings() -> dict:
    """What every conversation in Ask carries in its own settings, on
    either face: the per-message context hook, named only when its script
    is there. The chat adds a discussion's rules on top (`_settings`); the
    terminal's file adds its model and the platform deny-list
    (`server._terminal_settings`). Empty when there is nothing to add."""
    hook = CONTEXT_HOOK or ""
    if not (hook and os.path.isfile(hook)):
        return {}
    return {"hooks": {"UserPromptSubmit": [{"hooks": [{
        "type": "command",
        "command": f"python3 {hook}",
        "timeout": CONTEXT_HOOK_TIMEOUT,
    }]}]}}


# Installed by the server: ``fn(session) -> str``, the system prompt a
# fresh process is spawned with. None (a test, or this module on its own)
# means no prompt is appended, which is what the chat did before.
PROMPT_PROVIDER = None

# The reads `ANALYST_DENIED` refuses for COST rather than because they
# act, and the one tool that offers endings — a discussion is exactly
# where offering them belongs.
_DISCUSS_FREE = frozenset((
    f"{engine.MCP}offer_resolutions", f"{engine.MCP}render_template",
    f"{engine.MCP}get_camera_snapshot", f"{engine.MCP}cast_look",
    f"{engine.MCP}igor_panel_picture", f"{engine.MCP}igor_look_picture", "WebFetch", "WebSearch",
))
# Every tool that can change the house, a file or anything else: the
# analyst's deny list less the reads above, plus the one file editor that
# list predates.
DISCUSS_ASK = tuple(
    [t for t in engine.ANALYST_DENIED if t not in _DISCUSS_FREE]
    + ["MultiEdit"])
# With "Let brAIn act without asking" on, a discussion asks about CHANGING
# Home Assistant and nothing else: every acting Home Assistant tool and the
# file editors (the config is Home Assistant), never the shell or a read.
# Working out a plan may take any command it needs; making the change
# waits for the person — an approval card, or the plan's Apply.
DISCUSS_HA_ASK = tuple(t for t in DISCUSS_ASK if t != "Bash")
# …and everything else is pre-approved, so nothing between the person and
# the plan asks. The whole Home Assistant server is allowed by its server
# rule and the acting tools above are asked anyway, because an ask rule
# outranks an allow rule in the CLI's own evaluation (deny, ask, allow).
DISCUSS_FREE_RUN = (
    "Bash", "Read", "Glob", "Grep", "LS", "NotebookRead", "WebFetch",
    "WebSearch", "TodoWrite", "Task", "Agent", engine.MCP.rstrip("_"),
)

# Flags a CLI from before they existed refuses at startup, naming them on
# stderr. Each is dropped for this add-on run and the spawn retried, so a
# CLI a version behind loses the feature and keeps the chat —
# `--permission-prompt-tool`'s arrangement, generalised.
_OPTIONAL_FLAGS = (
    ("permission-prompt-tool", "_prompt_tool_ok"),
    ("permission-mode", "_mode_ok"),
    ("append-system-prompt", "_system_ok"),
    ("--settings", "_settings_ok"),
)

# **"Let brAIn act without asking" is a permission MODE, and a discussion
# names its own** (`permission_mode`, `_permission_mode`). With the switch on
# the chat spawns with ``--permission-mode bypassPermissions`` (read off the
# installed CLI's own option table, which also accepts ``default``), so no
# approval card appears. Three things stay guarded, and none of them is a
# prompt for this to skip:
#
# * **Deny rules are evaluated BEFORE the mode.** The CLI's own permission
#   check returns a deny from a rule ahead of the branch that lets bypass
#   allow everything else (read off the 2.1.289 bundle), so the platform
#   deny-list in settings.local.json still holds — and it is put on the
#   argv as well (`--disallowedTools`), so it holds on a box whose project
#   settings could not be written.
# * **PreToolUse hooks run in every mode**, so brain-protect-hook.py still
#   refuses a shell service call or a file-tool YAML edit reaching a
#   protected entity, and the edit snapshot still feeds `brain undo`. The
#   MCP server's `protected_entities` chokepoint is a refusal inside the
#   tool, which no mode reaches. What is NOT covered, and every sentence a
#   person reads about this switch says so: the hook matches the obvious
#   shell shapes, so a command that reaches a protected entity some other
#   way (a heredoc into automations.yaml, a URL built in pieces) now runs
#   unasked; and a change made by a shell command reaches no undo journal.
# * **A discussion follows the switch like the rest of the chat.** It used
#   to spawn with ``--permission-mode default`` and ask before every change
#   to Home Assistant even with the switch on, and its prompt said "do not
#   try to make a change here" — so a person who asked the conversation to
#   repoint three templates was told to press a Plan button instead. The
#   owner's rule is that the chat does what it is asked: switch on, a
#   discussion runs in bypass with nothing asked (`_discuss_rules`); switch
#   off, every acting tool is an approval card, exactly as before.
#
# A change reaches an idle conversation on its next message through the
# respawn `send` already does (`_spawned_mode`, the `_spawned_model` rule);
# one that is mid-answer keeps the mode it was started with until then.

# What a can_use_tool request's `permission_suggestions` may hand back as
# "Always allow this", in the CLI SDK's own PermissionUpdate shape. Only a
# rule that ALLOWS, only the two destinations that end with this add-on —
# the conversation (`session`) and /config/.claude/settings.local.json
# (`localSettings`, which run.sh rewrites at every start) — and only the
# one mode that is not a permission switch in disguise. A suggestion naming
# the user or project settings would outlast the add-on's own rewrite and
# reach runs nobody was looking at, so it is dropped rather than offered.
SUGGESTION_DESTINATIONS = ("session", "localSettings")
MAX_SUGGESTIONS = 6
MAX_SUGGESTION_RULES = 12

# ---------------------------------------------------------------------------
# The ways a finding could end, offered inside the conversation about it
# ---------------------------------------------------------------------------
#
# Discussing a finding is how you work out what to actually DO about it, and
# until now the conversation could not hand that back: the four endings above
# the composer are generic — "I fixed it", "Wrong" — while the useful answer
# is the specific one the conversation just arrived at ("the CR2032 is flat;
# replace it", "that cupboard is never opened"). Typing it into the reason box
# afterwards means saying the same thing twice.
#
# So Claude offers the endings as buttons, by calling the MCP server's
# `offer_resolutions`. That tool changes nothing anywhere — the panel is
# already streaming this conversation, so **the call itself is the offer**,
# read off the stream here. Which is why this is a tool and not a fenced block
# in the reply: prose is what gets reworded, a tool call is schema-validated
# by the CLI before it is sent, and nothing model-authored lands in the bubble
# where the card is supposed to be.
#
# Three things keep it honest.
#
# **The press is the consent.** Claude proposes; nothing is settled until a
# person presses, and a press goes to the same `/api/finding/{ts}/{verb}`
# route the tab's own buttons use — one ending, one implementation, whichever
# surface it was given on.
#
# **The label IS the record.** One string per option: it is both the button
# and the note that ending writes, so there is no second string a person
# cannot see before they press. That is what makes a model-written memory
# line acceptable — you read it on the button.
#
# **No resolution touches the house.** The verbs are the three that record a
# DECISION (done, wrong, todo), `advice`, which puts a sentence on the card,
# and `plan`, which buys the READ-ONLY plan run with the change the
# conversation agreed as its brief. "Fix it" as an action — Apply, the one
# press that sends Claude at the house — is deliberately not offerable: it
# stays on the card, under the plan a person read, pressed deliberately.
# `plan` exists because a discussion that agreed a change had nowhere to
# take it but the chat itself, which acted directly: no plan on the row, no
# fix window, no Undo. Its press is `/api/finding/{ts}/fix` with the label
# as the brief, so agreement goes through the same plan → Apply → Undo
# path every other change on the card takes, and nothing changes before
# Apply.
RESOLUTION_TOOL = "offer_resolutions"
RESOLUTION_VERBS = ("done", "wrong", "todo", "advice", "plan")
MAX_RESOLUTIONS = 4
MAX_RESOLUTION_LABEL = 90
# `advice` is the one kind whose label is a paragraph rather than a
# button's worth of words: it is the sentence that replaces "What you'd
# need to do" on the card, so it takes the store's own cap for that field
# (`findings_store.MAX_FIX`) and not a button's. `plan`'s label is a
# change described exactly enough to plan, so it takes the same.
MAX_ADVICE_LABEL = 600
_LABEL_CAP = {"advice": MAX_ADVICE_LABEL, "plan": MAX_ADVICE_LABEL}


def resolution_offer(name: str, args: object) -> list[dict] | None:
    """The options in an `offer_resolutions` call, or None if it is not one.

    Pure over the wire shape, which is why it is here rather than in the
    server: the MCP tool name arrives prefixed (`mcp__home-assistant__…`) and
    the arguments arrive as whatever the model wrote. A call this cannot read
    is **not** an offer — it falls through to the ordinary tool chip, so the
    error the MCP server sends back is visible and Claude can correct it,
    rather than a card silently rendering with nothing on it.
    """
    if not isinstance(name, str) or not name.endswith(RESOLUTION_TOOL):
        return None
    if not isinstance(args, dict):
        return None
    raw = args.get("options")
    if not isinstance(raw, list) or not raw:
        return None
    out = []
    for option in raw[:MAX_RESOLUTIONS]:
        if not isinstance(option, dict):
            continue
        label = option.get("label")
        verb = option.get("kind")
        if not isinstance(label, str) or not label.strip():
            continue
        if verb not in RESOLUTION_VERBS:
            continue
        out.append({"label": label.strip()[:_LABEL_CAP.get(
            verb, MAX_RESOLUTION_LABEL)], "verb": verb})
    return out or None


# A tool call the permission set refused fails like any other tool call, and
# "that broke" and "brAIn was not allowed to do that" are different things to
# be told — the first sends you debugging, the second sends you to Settings.
# Headless `-p` cannot prompt, so a refusal here is final: the call never
# ran, and the next thing Claude says is written around a gap it could not
# fill. The panel needs to be able to say which happened.
#
# The signal is the CLI's own wording, because nothing structured comes back
# on this path. That makes the match deliberately narrow: **bare "permission
# denied" is not on this list**, because that is what the kernel says when a
# perfectly permitted `Bash` call touches a file it cannot read, and calling
# an ordinary EACCES a policy decision is a worse lie than staying quiet. A
# missed denial reads as an error, which is what it read as before.
_DENIED_RE = re.compile(
    r"requested permissions?"          # "Claude requested permissions to use Bash"
    r"|n[o']t granted"                 # "…but you haven't granted it yet"
    r"|not allowed to (?:use|run)"
    r"|declined to answer",            # a skipped question card — ours, below
    re.I,
)

# The one tool whose "permission request" is really the question itself.
# Interactively the CLI draws its own picker for it; headlessly the request
# arrives as `can_use_tool` like any other, and the *answers* ride back in
# `updatedInput` — the CLI's own permission component does exactly this
# (`{...input, answers: {"<question text>": "<answer>"}}`, multi-select
# comma-separated), so a generic Allow button used to send the tool an empty
# answer sheet and the turn fell over. The panel renders it as a question
# card instead, and the allow path refuses to run without the answers.
QUESTION_TOOL = "AskUserQuestion"

# Tool calls whose "arguments" are really the interesting content, so the
# chip shows that rather than a JSON blob.
_TOOL_SUMMARY_KEYS = (
    "file_path", "path", "pattern", "command", "url", "query",
    "entity_id", "prompt", "description", "notebook_path",
)


def _clip(text: str, limit: int) -> str:
    """A copy for the SCREEN, cut on a boundary and saying how much is
    hidden (`textclip.shown`). The CLI already holds the whole text."""
    return textclip.shown(str(text), limit)


def question_spec(args: dict) -> list[dict] | None:
    """The questions inside an AskUserQuestion call, in display shape.

    Defensive on purpose: the input is model-written and schema-validated by
    the CLI, but this parses it a second time because a malformed question
    must degrade to the ordinary permission card, never to a card the panel
    cannot draw. None means "not renderable as questions" and the caller
    falls back exactly there.
    """
    raw = args.get("questions")
    if not isinstance(raw, list) or not raw:
        return None
    questions = []
    for item in raw[:4]:
        if not isinstance(item, dict):
            continue
        text = str(item.get("question") or "").strip()
        if not text:
            continue
        options = []
        for opt in (item.get("options") or [])[:8]:
            if not isinstance(opt, dict):
                continue
            label = str(opt.get("label") or "").strip()
            if not label:
                continue
            options.append({
                "label": _clip(label, 200),
                "description": _clip(
                    str(opt.get("description") or "").strip(), 500),
            })
        questions.append({
            "question": _clip(text, 1000),
            "header": _clip(str(item.get("header") or "").strip(), 60),
            "options": options,
            "multi": bool(item.get("multiSelect")),
        })
    return questions or None


def tool_summary(name: str, args: dict) -> str:
    """One line describing a tool call, for the collapsed chip.

    The first recognised argument wins, because tool calls are overwhelmingly
    "do this thing to that one named object" — and the name of the object is
    the only part a reader scanning the transcript is looking for.
    """
    if not isinstance(args, dict):
        return ""
    for key in _TOOL_SUMMARY_KEYS:
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            return _clip(value.strip().splitlines()[0], 200)
    for value in args.values():
        if isinstance(value, str) and value.strip():
            return _clip(value.strip().splitlines()[0], 200)
    return ""


def _clean_rule(rule) -> dict | None:
    """One `{toolName, ruleContent?}` rule, or None for anything else."""
    if not isinstance(rule, dict):
        return None
    name = rule.get("toolName")
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        return None
    out = {"toolName": name.strip()}
    content = rule.get("ruleContent")
    if content is not None:
        if not isinstance(content, str) or len(content) > 500:
            return None
        out["ruleContent"] = content
    return out


def permission_updates(raw) -> list[dict]:
    """The suggestions "Always allow this" may hand back, cleaned.

    The input is the CLI's own `permission_suggestions` — PermissionUpdate
    objects, `{type, …, destination}` (its SDK's schema). Kept: `addRules`
    that ALLOW, `addDirectories`, and `setMode` to `acceptEdits`, each only
    to a destination in `SUGGESTION_DESTINATIONS`. Dropped, rather than
    passed through: a `replaceRules` (it would replace the reading
    allow-list run.sh writes), any removal, any other mode, and anything
    malformed — the CLI drops a malformed update itself, and a card that
    offers to always allow something the CLI then throws away is a press
    that does nothing it said.
    """
    if not isinstance(raw, list):
        return []
    out: list[dict] = []
    for item in raw[:MAX_SUGGESTIONS]:
        if not isinstance(item, dict):
            continue
        dest = item.get("destination")
        if dest not in SUGGESTION_DESTINATIONS:
            continue
        kind = item.get("type")
        if kind == "addRules" and item.get("behavior") == "allow":
            raw_rules = item.get("rules")
            if not isinstance(raw_rules, list):
                continue
            rules = [r for r in map(_clean_rule,
                                    raw_rules[:MAX_SUGGESTION_RULES])
                     if r is not None]
            if rules:
                out.append({"type": "addRules", "rules": rules,
                            "behavior": "allow", "destination": dest})
        elif kind == "addDirectories":
            dirs = item.get("directories")
            dirs = [d for d in dirs[:MAX_SUGGESTION_RULES]
                    if isinstance(d, str) and d.strip()] \
                if isinstance(dirs, list) else []
            if dirs:
                out.append({"type": "addDirectories", "directories": dirs,
                            "destination": dest})
        elif kind == "setMode" and item.get("mode") == "acceptEdits":
            out.append({"type": "setMode", "mode": "acceptEdits",
                        "destination": dest})
    return out


def _rule_words(rule: dict) -> str:
    name = rule["toolName"]
    if name.startswith("mcp__"):
        # mcp__home-assistant__call_service → call_service: the server name
        # is the same on every card, and the tool is what is being allowed.
        name = name.rsplit("__", 1)[-1]
    content = rule.get("ruleContent")
    return f"{name}({content})" if content else name


def suggestion_label(updates: list[dict]) -> str:
    """What "Always allow this" would allow, in a few words. "" for none."""
    parts: list[str] = []
    for update in updates:
        if update["type"] == "addRules":
            parts += [_rule_words(r) for r in update["rules"]]
        elif update["type"] == "addDirectories":
            parts += [f"files in {d}" for d in update["directories"]]
        elif update["type"] == "setMode":
            parts.append("every file edit")
    return _clip(", ".join(parts), 200) if parts else ""


def suggestion_reach(updates: list[dict]) -> str:
    """How long it lasts: `conversation` when every update stays in this
    process, `restart` when one is written to settings.local.json, which
    run.sh rewrites at the next start. "" for none."""
    if not updates:
        return ""
    if all(u["destination"] == "session" for u in updates):
        return "conversation"
    return "restart"


class ChatSession:
    """One live ``claude`` process, plus the transcript of what it said."""

    def __init__(self, session_id: str | None = None) -> None:
        self.proc: asyncio.subprocess.Process | None = None
        self.session_id: str | None = session_id if session_id \
            and safe_id(session_id) else None
        # This session OBJECT's handle, for a viewer to name it by. A fresh
        # conversation has no CLI id until its first answer, and "the
        # attached one" is shared by every device, so a viewer that sent
        # nothing more specific landed in whatever another device opened
        # last. The key never changes for the life of the object.
        self.key = uuid.uuid4().hex
        # Whether this process may read the household's past conversations
        # (`CONVERSATIONS_GRANT`): only a conversation the registry holds
        # for the person at the panel, never one made elsewhere (the
        # doctor's check), which is why the default is no.
        self.reads_conversations = False
        # What the CLI says about itself at startup: the model it resolved,
        # the directory it considers the project (which is what
        # `claude --resume` keys conversations by), its version, and whether
        # an API key is paying — see `_session_info`.
        self.info: dict = {}
        # Its slash commands, as it advertises them. Ours to display, not to
        # invent: a hardcoded list goes stale the moment someone adds a
        # command to /config/.claude/commands.
        self.commands: list[dict] = []
        # Set by the server from the same effective-model resolution every
        # other Claude path uses; kept as a plain attribute rather than an
        # import so this module never depends on the web layer.
        self.model = os.environ.get("BRAIN_MODEL", "")
        self.events: list[dict] = []
        # How much of the window the conversation is currently occupying.
        # {"tokens": int, "window": int} — window 0 when the model is one we
        # have no published figure for. Read off the CLI's own usage report
        # for the last turn, because the prompt it sent IS the context.
        self.context: dict = {}
        self.state = "idle"          # idle | starting | ready | busy | error
        self.error = ""
        self._subs: set[asyncio.Queue] = set()
        self._seq = 0
        self._lock = asyncio.Lock()
        # Serializes every stop-then-start swap (resume, reset, a model
        # change, an interrupt's fallback, a send's respawn). `_lock` only
        # guards one start(); it cannot stop a second resume from killing
        # the process a first resume is still watching — which is exactly
        # what jumping between conversations in the rail did: the first
        # resume's spawn died unspoken, start() read the OTHER conversation's
        # id off the session, decided the CLI no longer held it, dropped it,
        # and opened a fresh session while the pane showed the transcript
        # you had asked for. Everything typed then went into a conversation
        # nobody could see. With this lock the swaps run whole, in click
        # order, and the last click wins cleanly.
        self._swap_lock = asyncio.Lock()
        self._reader: asyncio.Task | None = None
        self._busy_since = 0.0
        # Set per spawn, the moment the CLI produces any event at all. A
        # process that exits before this is a process that failed to start,
        # which is a different fact from one that died mid-conversation.
        self._first_event: asyncio.Event = asyncio.Event()
        # True when the last start() had to abandon a --resume id and open a
        # fresh session instead. resume() reads it to answer honestly.
        self.resume_fell_back = False
        # The model the LIVE process was actually spawned with. `self.model`
        # is intent — the server refreshes it from settings on every request —
        # and a long-lived process does not follow intent, it follows its
        # argv. Comparing a pick against intent is how the picker learned to
        # answer "already that model" about a process still running the old
        # one; every "is a restart needed" question is asked of this instead.
        self._spawned_model: str | None = None
        # Set when the CLI reports a state only a respawn clears (the turn
        # cap). The next send restarts with --resume first, so the counter
        # resets and the conversation carries on.
        self._respawn_pending = False
        # Whether brAIn's Home Assistant tools were switched off when this
        # process started. It never gets them back by itself, so the next
        # send after they are on again restarts it.
        self._spawned_without_tools = False
        # Whether THIS process has finished a turn, and how many tasks it has
        # running in the background (helpers, long commands): it answers on
        # its own when they end, and they die with it.
        self._answered = False
        self.background = 0
        # The conversation `/clear` left behind: an event or two still carries
        # its id before the new one is named.
        self._cleared_id: str | None = None
        # The tool calls of helpers (sub-agents) that are on screen.
        self._helper_tools: set[str] = set()
        # Set when the person pressed Stop on the turn in flight, and cleared
        # when that turn's result arrives or the next turn is sent. The CLI
        # closes an interrupted turn as `error_during_execution`, the same
        # subtype a turn that broke carries, and this is what tells the two
        # apart.
        self._interrupt_requested = False
        # Which finding this conversation is about, set by the Discuss route
        # and cleared by reset(). It is stamped onto every `resolutions`
        # event rather than resolved when one is rendered, because the
        # transcript outlives this object: a panel restart replays the card,
        # and a card that had to ask the live session what it was about would
        # come back attached to nothing.
        self.finding_ts = 0
        # The approval the turn is waiting on, if any: what the panel's card
        # renders, and — via ``_pending_input`` — the untouched tool input the
        # allow answer must hand back (the CLI validates it against the
        # tool's schema, so the clipped display copy must never go).
        self.pending_permission: dict | None = None
        self._pending_input: dict = {}
        # The requests that arrived while a card was up, in order. The CLI
        # runs tools side by side and asks about each at once, and it waits
        # for every one of them: each gets its card when the one before it
        # is done with.
        self._permission_queue: list[dict] = []
        self._permission_timer: asyncio.Task | None = None
        # Cleared when the CLI rejects `--permission-prompt-tool stdio` at
        # startup (a version from before the value existed): the chat then
        # runs exactly as it did before the round-trip — refusals are final
        # and amber — instead of not running at all.
        self._prompt_tool_ok = True
        # The same, for the permission mode, the appended system prompt
        # and the chat's own `--settings` (see `_OPTIONAL_FLAGS`).
        self._mode_ok = True
        self._system_ok = True
        self._settings_ok = True
        # "Let brAIn act without asking", as the server last read it — set
        # on every request like `model`, never read from settings here, so
        # this module still does not depend on the web layer.
        self.skip_permissions = False
        # The `--permission-mode` the LIVE process was spawned with ("" for
        # none), for the `_spawned_model` reason: a switch flipped while a
        # conversation was open is intent, and only a respawn applies it.
        self._spawned_mode: str | None = None
        # The `permission_suggestions` of the pending ask, cleaned
        # (`permission_updates`) — what "Always allow this" hands back.
        self._pending_suggestions: list[dict] = []
        # What `--settings` the LIVE process was spawned with, for the
        # `_spawned_model` reason: a conversation that became a discussion
        # after its process started is still running without the ask rules,
        # and only a respawn gives it them.
        self._spawned_settings: str | None = None
        # When anything a listing shows moves (the state, the pending
        # approval), and when THIS session is the one asking. Installed by
        # the registry; None on a session nobody is holding, which is what
        # a test constructing one directly gets.
        self._on_change = None
        self._on_ask = None
        # When the CLI gives this conversation an id, or another one.
        self._on_id = None
        # When a reply has landed: the server names a person's chat by its
        # topic after the first one (`server._title_after_reply`, #1119).
        self._on_reply = None
        # Last time anything happened in here — what the cap's LRU reads.
        # Bumped by every event rather than by sends alone, so a session
        # answering in the background is not the one evicted for idleness.
        self.last_activity = time.time()
        # What a row has to say about itself that no event carries: that
        # the cap stopped its process (``evicted_at``) or that a --resume
        # fell back and the CLI no longer holds the conversation on screen
        # (``context_lost``, with ``lost_from`` naming the id that failed).
        # Persisted with the transcript rather than kept on the registry
        # alone, because a reload has to show the same row it showed before
        # — a "Paused to make room" that reads as plain "Paused" after a
        # restart is a pill that changes its story overnight.
        self.meta: dict = {}
        # The title its opener gave it, when one did (`server._ask_in_chat`,
        # also on the ledger as `run_sources.record_title`).
        self.named = ""
        self._load()

    # -- transcript ------------------------------------------------------

    def _load(self) -> None:
        path = transcript_path(self.session_id or "")
        if path is None:
            return
        try:
            data = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(data, dict):
            events = data.get("events")
            if isinstance(events, list):
                self.events = _reclassified(
                    [e for e in events if isinstance(e, dict)])[-MAX_EVENTS:]
                self._seq = max((e.get("seq") or 0) for e in self.events) if self.events else 0
            self.meta = _clean_meta(data.get("meta"))
            self.finding_ts = int(self.meta.get("finding_ts") or 0)
            if self.meta.pop("answering", None):
                self._cut_off()

    def _cut_off(self) -> None:
        """brAIn went down in the middle of an answer here, with no moment
        to write it: what Claude Code had filed of it is added, and a line
        says why it stops, instead of a question nobody answered."""
        asked = max((i for i, e in enumerate(self.events)
                     if e.get("type") == "user"), default=-1)
        kept = conversations.transcript(WORK_DIR, self.session_id or "")
        last = max((i for i, e in enumerate(kept)
                    if e.get("type") == "user"), default=-1)
        if asked >= 0 and last >= 0 and str(kept[last].get("text")).strip() \
                == str(self.events[asked].get("text")).strip():
            del self.events[asked + 1:]
            for event in conversations._pair_up(kept[last + 1:]):
                self._emit(event)
        self._emit({"type": "notice", "text": CUT_OFF})
        self._persist()

    def _persist(self) -> None:
        """Write this conversation's scrollback, if it has a name yet.

        A session with no CLI id is deliberately NOT persisted, rather than
        parked under a temporary name and renamed at ``init``. Every
        transcript worth keeping already has an id by the time it has
        anything in it: ``resume`` sets the id before it replays, and a
        live process announces its own inside its first event. The one
        thing that can exist without an id is the notice from a spawn that
        died before speaking — which the next attempt writes again — and
        buying it would cost a rename that has to race an id the resume
        fallback can change underneath it.
        """
        path = transcript_path(self.session_id or "")
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write.write_json(
                path, {"session_id": self.session_id, "events": self.events,
                       "meta": _clean_meta(self.meta)})
        except OSError:
            pass  # a lost scrollback is not worth failing a turn over

    def title(self) -> str:
        """The first thing a person said here, as a name for the row.

        The rail joins the CLI's own listing for its titles; this is for the
        places that only have the live session — the toast that says which
        background conversation is asking for an approval.
        """
        if self.named:
            return textclip.clip(self.named, 60)
        for event in self.events:
            if event.get("type") == "user" and event.get("text"):
                # The list's rule: an opener brAIn wrote is named by what it
                # is about, and a person's words are the title as they typed.
                return textclip.clip(
                    conversations.title_for(str(event["text"])), 60)
        return ""

    # -- what the registry watches ---------------------------------------

    def _changed(self) -> None:
        """Tell the registry something a listing shows has moved."""
        if self._on_change is None:
            return
        try:
            self._on_change(self)
        except Exception:  # noqa: BLE001 — a listing must never fail a turn
            pass

    def _replied(self) -> None:
        if self._on_reply is None:
            return
        try:
            self._on_reply(self)
        except Exception:  # noqa: BLE001 — same rule
            pass

    def _identified(self) -> None:
        if self.events:
            # The first message of a new chat had no id to be kept under.
            self._persist()
        if self._on_id is not None:
            try:
                self._on_id(self)
            except Exception:  # noqa: BLE001 — same rule
                pass
        self._changed()

    def _asked(self) -> None:
        if self._on_ask is None:
            return
        try:
            self._on_ask(self)
        except Exception:  # noqa: BLE001 — same rule
            pass

    def snapshot(self) -> dict:
        return {
            "type": "snapshot",
            "events": self.events,
            "state": self.state,
            "error": self.error,
            "session_id": self.session_id,
            "key": self.key,
            "info": self.info,
            "commands": self.commands,
            "context": self.context,
            # A reload mid-approval must repaint the card, or the turn sits
            # "busy" over a question that is no longer on anyone's screen.
            "permission": self.pending_permission,
            # Which card this conversation is about, so the strip above the
            # composer follows the conversation on screen rather than
            # whichever one was discussed last in this browser.
            "finding_ts": self.finding_ts or 0,
        }

    # -- subscribers -----------------------------------------------------

    def subscribe(self) -> asyncio.Queue:
        # Bounded: a browser tab that stopped reading (a suspended phone,
        # usually) must not grow a queue until the add-on runs out of memory.
        # An overflowing subscriber is dropped and reconnects to a snapshot,
        # which is strictly better than losing the process it was watching.
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)

    def _emit(self, event: dict, *, keep: bool = True) -> dict:
        self._seq += 1
        event["seq"] = self._seq
        event.setdefault("ts", time.time())
        self.last_activity = event["ts"]
        if keep:
            self.events.append(event)
            if len(self.events) > MAX_EVENTS:
                del self.events[:len(self.events) - MAX_EVENTS]
        for q in list(self._subs):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                # A subscriber this far behind is not consuming. Dropping
                # the queue alone left its stream awaiting a queue nothing
                # would ever feed again — an open connection carrying only
                # pings, which the client reads as "live" while receiving
                # nothing. Swap its oldest buffered event for a poison pill
                # so the stream ends and the client reconnects to a fresh
                # snapshot.
                self._subs.discard(q)
                try:
                    q.get_nowait()
                    q.put_nowait({"event": "__overflow__"})
                except (asyncio.QueueEmpty, asyncio.QueueFull):
                    # Raced by the consumer waking up: either it drained the
                    # queue (Empty) or refilled it (Full). Both mean it is
                    # alive after all — no pill needed; unsubscribing was
                    # already done and the stream ends on its own.
                    pass
        return event

    def _take_context(self, usage: object) -> None:
        """Record how full the context is, from one model call's usage.

        The CLI reports what it *sent*, and what it sent is the conversation
        so far — so that call's input tokens are the context in use. Cache
        reads count: a cached prompt is still occupying the window, it is
        just cheaper. Output does not, until it comes back as input on the
        next call, which it will and this will then say so.

        **One call, never the turn.** This used to read the `result` event,
        whose `usage` is the whole turn added up — every model call the CLI
        made while working, each of which re-sent the conversation. A turn
        that ran ten tools therefore reported roughly ten conversations'
        worth of tokens, which is how the pill came to claim several times
        the window it was measuring against. The per-call number lives on
        the `assistant` event, so that is what feeds this; a turn now
        reports the same size whether it took one tool call or thirty.
        """
        if not isinstance(usage, dict):
            return
        tokens = sum(
            value for key, value in usage.items()
            if key in ("input_tokens", "cache_read_input_tokens",
                       "cache_creation_input_tokens")
            and isinstance(value, int) and value > 0
        )
        if tokens <= 0:
            return
        model = (self.info.get("model") or self.model or "")
        context = {"tokens": tokens, "window": context_window(model)}
        if context != self.context:
            self.context = context
            self._emit({"type": "context", **context}, keep=False)

    def _rewindow(self) -> None:
        """Re-derive the window after the CLI announces which model it is.

        The token count is a fact about the conversation and survives a
        model change — the conversation does, that is what --resume is for.
        The *window* is a fact about the model, so a pick that moves from
        Sonnet to Haiku leaves the pill dividing by 1M when the answer is
        200K: it read "42k / 1000k · 4%" for a window it fills 21% of, and
        it stayed wrong until the next turn happened to refresh it. A
        percentage against the wrong denominator is the failure this pill
        was rewritten to stop making, so it is corrected the moment the new
        process says what it is.
        """
        tokens = self.context.get("tokens") or 0
        if tokens <= 0:
            return
        window = context_window(self.info.get("model") or self.model or "")
        if window == self.context.get("window"):
            return
        self.context = {"tokens": tokens, "window": window}
        self._emit({"type": "context", **self.context}, keep=False)

    def _helper_step(self, norm: dict) -> bool:
        """Whether something a helper (sub-agent) did is shown here.

        What it says is said to Claude, not to the person, and what it sent
        is not this conversation's context: its words drawn as text were a
        second answer beside the real one. Its tool calls are steps of the
        turn that waits for it, and of no turn once that one is over; a
        result is shown when its call was, so a step never stays open."""
        if norm["type"] == "tool" and self.state == "busy":
            self._helper_tools.add(norm["id"])
            return True
        return norm["type"] == "tool_result" and norm["id"] in self._helper_tools

    def _conversation_cleared(self) -> None:
        """`/clear`: the CLI has started a new conversation in this process.

        The one before it is kept as it was, under its own id, and this
        pane starts again: the id comes with the `init` that follows. That
        one is answered: `answering` was set by the `/clear` itself."""
        self.meta.pop("answering", None)
        self._persist()
        self._cleared_id = self.session_id
        self.session_id = None
        self.named = ""
        self.events = []
        self.context = {}
        self.meta = {}
        self.about(self.finding_ts)
        self._emit({"type": "cleared"}, keep=False)
        self._emit({"type": "context", "tokens": 0, "window": 0}, keep=False)
        self._emit({"type": "notice", "text":
                    "Started fresh. What was said before /clear is still in "
                    "your chats."})

    def _compacted(self, facts: object) -> None:
        """The CLI summed up the older part of the conversation, by itself
        when it filled up or because somebody asked with `/compact`."""
        self._emit({"type": "notice", "text": conversations.COMPACTED})
        tokens = facts.get("post_tokens") if isinstance(facts, dict) else None
        if isinstance(tokens, int) and tokens > 0:
            self._take_context({"input_tokens": tokens})

    def _set_commands(self, commands: list) -> None:
        clean = []
        for item in commands:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            if not isinstance(name, str) or not name:
                continue
            # Internal plumbing the CLI exposes but nobody types.
            if name.startswith("__"):
                continue
            clean.append({
                "name": name,
                "description": _clip(item.get("description") or "", 300),
                "hint": _clip(item.get("argumentHint") or "", 60),
            })
        clean.sort(key=lambda c: c["name"])
        if clean == self.commands:
            return
        self.commands = clean
        self._emit({"type": "commands", "commands": clean}, keep=False)

    def _set_state(self, state: str, error: str = "") -> None:
        self.state = state
        self.error = error
        # Not kept in the transcript: state is a fact about now, and a
        # replayed "busy" from last Tuesday is a spinner that never stops.
        self._emit({"type": "state", "state": state, "error": error}, keep=False)
        # Whether a row in the rail says "answering…" is exactly this,
        # so the listing is refreshed from here rather than polled.
        self._changed()

    # -- what this conversation is about --------------------------------

    def about(self, finding_ts: int) -> None:
        """Make this a conversation about one finding, or about nothing.

        The subject is the session's and never the model's (it stamps every
        resolution card), and it is kept in `meta` because it also decides
        what the process may do unasked — see `DISCUSS_ASK`.
        """
        try:
            ts = int(finding_ts or 0)
        except (TypeError, ValueError):
            ts = 0
        self.finding_ts = ts if ts > 0 else 0
        if self.finding_ts:
            self.meta["finding_ts"] = self.finding_ts
        else:
            self.meta.pop("finding_ts", None)

    def _settings(self) -> dict:
        """The chat's own `--settings`: the context hook, and a discussion's
        ask rules. Empty when there is nothing to add."""
        out: dict = conversation_settings()
        if self.finding_ts:
            out["permissions"] = self._discuss_rules()
        return out

    def _discuss_rules(self) -> dict:
        """A discussion's permission rules. Switch off: ask before every
        acting tool, so a change is an approval card the person presses.
        Switch on: nothing asks — a discussion is the chat, and the owner's
        rule is that the chat does what it is asked."""
        if self.skip_permissions:
            return {"allow": list(DISCUSS_FREE_RUN)}
        return {"ask": list(DISCUSS_ASK)}

    def _permission_mode(self) -> str:
        """The `--permission-mode` this conversation should spawn with.

        A discussion names `default` whatever the switch says; otherwise
        the switch decides, and off is no flag at all — the CLI's own
        default, which is what every release before this sent.
        """
        if self.skip_permissions:
            return permission_mode.CHAT_BYPASS
        if self.finding_ts:
            return permission_mode.CHAT_DISCUSS
        return ""

    def _mode_arg(self) -> str:
        """What actually goes on the argv: nothing once a CLI refused the
        flag, which is asking — the direction a dropped guard may fall."""
        return self._permission_mode() if self._mode_ok else ""

    def _settings_arg(self) -> str:
        if not self._settings_ok:
            return ""
        settings = self._settings()
        return json.dumps(settings, separators=(",", ":")) if settings else ""

    def _system_prompt(self) -> str:
        """What the server says this process should be told, or nothing.
        Never raises: a prompt that could not be composed is a chat that
        starts the way it always did, not one that does not start."""
        if not self._system_ok or PROMPT_PROVIDER is None:
            return ""
        try:
            text = PROMPT_PROVIDER(self)
        except Exception:  # noqa: BLE001 — a prompt is never worth a spawn
            return ""
        return str(text or "").strip()

    def _drop_rejected_flag(self, detail: str) -> bool:
        """Turn off the one optional flag a CLI refused at startup.

        True when something was dropped (so a respawn may help), False when
        the stderr names nothing this can drop — a real failure, reported
        as one."""
        for marker, attr in _OPTIONAL_FLAGS:
            if getattr(self, attr) and marker in (detail or ""):
                setattr(self, attr, False)
                return True
        return False

    # -- process ---------------------------------------------------------

    def _argv(self) -> list[str]:
        argv = engine._claude_argv() + [
            "-p",
            "--verbose",
            "--input-format", "stream-json",
            "--output-format", "stream-json",
            "--include-partial-messages",
        ]
        if MAX_TURNS > 0:
            argv += ["--max-turns", str(MAX_TURNS)]
        if self._prompt_tool_ok:
            # "stdio" routes permission questions back up this pipe as
            # `can_use_tool` control requests — the same wire the Agent SDK's
            # canUseTool callback rides — so a call outside the allow-list
            # becomes a question on the person's screen instead of a silent
            # refusal Claude writes around. Rules still short-circuit: the
            # CLI only asks where the interactive TUI would have prompted.
            argv += ["--permission-prompt-tool", "stdio"]
        mode = self._mode_arg()
        if mode:
            argv += ["--permission-mode", mode]
            if mode == permission_mode.CHAT_BYPASS:
                # The CLI checks deny rules before the mode, so the
                # project file's platform deny-list already holds here; the
                # same list on the argv makes it hold on a box whose
                # settings.local.json could not be written, which is the
                # one mode where a missing rule would mean nothing asks.
                argv += ["--disallowedTools",
                         ",".join(engine.PLATFORM_DENIED)]
        system = self._system_prompt()
        if system:
            # Appended, never replacing: the CLI's own prompt is what it
            # knows about calling tools, which is most of what a chat does.
            argv += ["--append-system-prompt", system]
        settings = self._settings_arg()
        if settings:
            argv += ["--settings", settings]
        elif self.finding_ts and not self.skip_permissions:
            # A discussion whose CLI refused `--settings` cannot ASK before
            # it acts, so with the switch off it may not act: the same tools
            # are forbidden outright. Failing closed costs a discussion its
            # changes, which the `plan` resolution makes anyway; failing
            # open would be the ask kept by a sentence.
            argv += ["--disallowedTools", ",".join(DISCUSS_ASK)]
        if self.model:
            # Kept on the argv even when resuming: a resumed session
            # otherwise continues on the model it remembers, which is the
            # opposite of what a person who just picked one meant. Empty
            # means "the CLI's own choice" — there is nothing to pass, so a
            # resume then does keep the conversation's model.
            argv += ["--model", self.model]
        if self.session_id:
            # A conversation the CLI's clean-up deleted (over 30 days old)
            # is put back from brAIn's archive first, so `--resume` finds it.
            conversations.restore_archived(WORK_DIR, self.session_id)
            argv += ["--resume", self.session_id]
        return argv

    def alive(self) -> bool:
        return self.proc is not None and self.proc.returncode is None

    async def start(self) -> None:
        """Spawn the CLI, resuming the previous conversation if there is one.

        A resume that fails (the CLI's session store was cleared, or the
        conversation is from an incompatible version) is not fatal: it falls
        back to a fresh session, because a chat tab that refuses to open is
        worse than one that has forgotten last week. That fallback is real,
        not aspirational: the spawn is watched until the CLI says its first
        word, and a process that dies before speaking while `--resume` was
        on its argv has its id dropped and is respawned fresh — with a
        notice in the transcript, because a conversation silently losing
        its context is worse than one that says it has.
        """
        async with self._lock:
            if self.alive():
                return
            self.resume_fell_back = False
            self._set_state("starting")
            # What --resume will carry, if anything. The fallback below may
            # only drop THIS id: deciding "the CLI no longer holds it" about
            # an id this spawn never asked for is how a raced resume used to
            # throw away the conversation the person had just picked.
            attempted = self.session_id
            if not await self._spawn_watched():
                return
            # A process's stderr can only be read once, and three branches
            # below want it — so a dead spawn's tail is taken here and
            # carried, not re-read.
            detail = ""
            if not self._first_event.is_set() and not self.alive():
                detail = await self._stderr_tail(self.proc)
                # A CLI from before one of the optional flags existed
                # refuses it at startup and names it on stderr — first of
                # them `--permission-prompt-tool stdio`, which loses the
                # approval round-trip, not the chat. Drop the flag for this
                # add-on run and try again, once per flag.
                while self._drop_rejected_flag(detail):
                    if not await self._spawn_watched():
                        return
                    detail = "" if self._first_event.is_set() or self.alive() \
                        else await self._stderr_tail(self.proc)
            if not self._first_event.is_set() and attempted \
                    and self.session_id == attempted and not self.alive():
                # Died before speaking, with --resume on the argv: the CLI
                # no longer has this conversation. Fall back to a fresh
                # session rather than leaving a chat tab that cannot open.
                self.resume_fell_back = True
                self.session_id = None
                # The row's version of the notice below: what the composer
                # says until the next message, and what a reload repaints.
                self.meta["context_lost"] = True
                self.meta["lost_from"] = attempted
                self._emit({"type": "notice", "text":
                            "Claude Code could not resume this conversation"
                            + (f" ({detail})" if detail else "")
                            + ". The transcript above is still shown, but the "
                            "next message starts a fresh session without its "
                            "context."})
                self._persist()
                if not await self._spawn_watched():
                    return
            if not self.alive() and not self._first_event.is_set():
                # Died before speaking with nothing to resume: a startup
                # failure, and the stderr tail is the only witness. (After a
                # resume fallback this is a new process whose stderr is still
                # unread; on the same process the earlier read is carried.)
                detail = await self._stderr_tail(self.proc) or detail
                self._set_state(
                    "error", detail or "Claude exited before it was ready.")
                return
            # A process is running again, however it came to be: whatever
            # the cap did to this row is over.
            self.meta.pop("evicted_at", None)
            self._set_state("ready")
            if self.resume_fell_back:
                # The fresh process has named itself by now, so the notice
                # and the row's `context_lost` land under the id a reload
                # will look them up by — the persist inside the fallback
                # branch had no id to write to.
                self._persist()

    async def _tools_are_back(self) -> bool:
        return self._spawned_without_tools and not await asyncio.to_thread(
            house_tools.switched_off)

    async def _spawn_watched(self) -> bool:
        """Spawn, then wait for the CLI's first event, its death, or a
        deadline — whichever comes first. False only when the spawn itself
        raised (the state is already set to say so)."""
        try:
            await self._spawn()
        except FileNotFoundError:
            self._set_state("error", "The Claude CLI was not found in this add-on.")
            return False
        except OSError as exc:
            self._set_state("error", f"Could not start Claude: {exc}")
            return False
        proc = self.proc
        assert proc is not None
        waiters = [asyncio.ensure_future(self._first_event.wait()),
                   asyncio.ensure_future(proc.wait())]
        try:
            await asyncio.wait(waiters, timeout=START_GRACE,
                               return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in waiters:
                task.cancel()
        return True

    async def _stderr_tail(self, proc) -> str:
        """Whatever the CLI managed to say on stderr, bounded both ways."""
        if proc is None or proc.stderr is None:
            return ""
        try:
            raw = await asyncio.wait_for(proc.stderr.read(), 2)
            return raw.decode("utf-8", "replace").strip()[-400:]
        except (asyncio.TimeoutError, ValueError, OSError):
            return ""

    async def _spawn(self) -> None:
        self._first_event = asyncio.Event()
        self._permission_queue.clear()
        self._drop_pending_permission()
        self._respawn_pending = False
        self._answered = False
        self._cleared_id = None
        self.background = 0
        self._helper_tools.clear()
        self._spawned_without_tools = await asyncio.to_thread(
            house_tools.switched_off)
        self.proc = await asyncio.create_subprocess_exec(
            *self._argv(),
            cwd=WORK_DIR if os.path.isdir(WORK_DIR) else None,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            # `chat` is a channel somebody is watching: the action gate
            # may ask here, where an unattended run is refused instead.
            env={**engine._claude_env(), "BRAIN_CHANNEL": "chat",
                 **({CONVERSATIONS_GRANT: "1",
                     CONVERSATIONS_KEY_ENV: conversations_key()}
                    if self.reads_conversations else {})},
            limit=1024 * 1024,
        )
        # What this process actually runs, as distinct from what the panel
        # currently wants — see set_model() and send() for who compares them.
        self._spawned_model = self.model
        self._spawned_settings = self._settings_arg()
        self._spawned_mode = self._mode_arg()
        self._reader = asyncio.create_task(
            self._read_loop(self.proc, self._first_event))
        if self._prompt_tool_ok:
            # The SDK's opening move, and what turns the permission flag on:
            # without an initialize the CLI has no client it trusts to answer
            # `can_use_tool`, so it never asks. Best effort — a CLI that
            # ignores it simply never asks either, which is the old behavior.
            try:
                assert self.proc.stdin is not None
                self.proc.stdin.write((json.dumps({
                    "type": "control_request",
                    "request_id": f"init-{int(time.time() * 1000)}",
                    "request": {"subtype": "initialize"},
                }) + "\n").encode())
                await self.proc.stdin.drain()
            except (OSError, ConnectionResetError, AssertionError):
                # The process is already gone; start() is about to find out.
                pass

    async def _read_loop(self, proc: asyncio.subprocess.Process,
                         first_event: asyncio.Event) -> None:
        assert proc.stdout is not None
        try:
            while True:
                try:
                    line = await proc.stdout.readline()
                except (ValueError, asyncio.LimitOverrunError):
                    # One oversized line (a tool result bigger than the
                    # stream limit). Skip it rather than tearing down a
                    # working session.
                    continue
                if not line:
                    break
                raw = line.decode("utf-8", "replace").strip()
                if not raw:
                    continue
                try:
                    event = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                if event.get("startup_failure_reason") \
                        == "resume_target_not_found":
                    # The one event that is not the process coming up: it
                    # says it has no such conversation, and exits. `start`
                    # falls back on a process that died without a word.
                    continue
                # Any parsed event proves the process came up. Not just
                # init: which event a given CLI version sends first is its
                # business, and the watcher only asks "did it speak". Bound
                # per spawn, so a reader winding down after a respawn cannot
                # vouch for a process it never read.
                first_event.set()
                sid = event.get("session_id")
                if isinstance(sid, str) and sid \
                        and sid not in (self.session_id, self._cleared_id):
                    self.session_id = sid
                    self._identified()
                # The permission round-trip rides the control channel, not
                # the transcript: the CLI asks, a person answers, and only
                # the tool call's eventual result is conversation.
                if event.get("type") == "control_request":
                    request = event.get("request") or {}
                    if request.get("subtype") == "can_use_tool":
                        self._take_permission_request(event)
                    else:
                        # Anything else the CLI asks over this channel gets
                        # an honest error back, never silence: a control
                        # request is a question the CLI is *waiting on*, and
                        # dropping one from a newer CLI is how a turn hangs
                        # forever on a feature this panel has never heard of.
                        self._refuse_control(event)
                    continue
                if event.get("type") == "control_cancel_request":
                    # The CLI withdrew the question (the turn was
                    # interrupted, usually). A card for it would be a
                    # question nobody is asking anymore.
                    rid = str(event.get("request_id") or "")
                    self._permission_queue = [
                        e for e in self._permission_queue
                        if str(e.get("request_id")) != rid]
                    if self.pending_permission \
                            and self.pending_permission.get("id") == rid:
                        self._drop_pending_permission()
                    continue
                if event.get("type") == "conversation_reset":
                    self._conversation_cleared()
                    continue
                # Two events describe the session rather than the
                # conversation. They are state, not transcript — kept on the
                # session and sent live, so a reconnect gets them in the
                # snapshot instead of waiting for the CLI to repeat itself.
                if event.get("type") == "system":
                    if event.get("subtype") == "init":
                        if self.state == "ready" and self._answered:
                            # A turn nobody sent: something Claude left
                            # running in the background has finished and it
                            # carries on by itself. Every turn opens with an
                            # init and closes with a result. Only after one
                            # result, because an older CLI also says init as
                            # it starts, with no turn behind it.
                            self._busy_since = time.time()
                            self._set_state("busy")
                        self.info = _session_info(event)
                        self._emit({"type": "info", "session_id": self.session_id,
                                    **self.info}, keep=False)
                        self._rewindow()
                        if not self.commands and event.get("slash_commands"):
                            self._set_commands([
                                {"name": name} for name in event["slash_commands"]
                                if isinstance(name, str)])
                    elif event.get("subtype") == "commands_changed":
                        self._set_commands(event.get("commands") or [])
                    elif event.get("subtype") == "background_tasks_changed":
                        self.background = len(event.get("tasks") or [])
                    elif event.get("subtype") == "compact_boundary":
                        self._compacted(event.get("compact_metadata"))
                helper = bool(event.get("parent_tool_use_id"))
                if event.get("type") == "assistant" and not helper:
                    # Per-call usage — see _take_context on why the turn's
                    # own total is the wrong number here.
                    self._take_context(
                        (event.get("message") or {}).get("usage"))
                for norm in _normalise(
                        event, interrupted=self._interrupt_requested,
                        model=self.info.get("model") or ""):
                    if helper and not self._helper_step(norm):
                        continue
                    if norm["type"] == "resolutions":
                        # Never the model's own idea of which finding: it is
                        # not asked, so it cannot name the wrong one. A zero
                        # here is a conversation that is not about a finding,
                        # which the card says out loud rather than offering
                        # buttons that would settle nothing.
                        norm["finding_ts"] = self.finding_ts
                    # Deltas and run stats are live-only: the assistant event
                    # that follows carries the same text as a whole block, so
                    # keeping both would double every answer in the
                    # transcript a reload repaints.
                    self._emit(norm, keep=norm.pop("_keep", True))
                if event.get("type") == "result":
                    note_cli_window(self.info.get("model") or "",
                                    event.get("modelUsage"))
                    self._rewindow()
                    self._interrupt_requested = False
                    if event.get("subtype") == "error_max_turns":
                        # The cap spans this process, however this CLI counts
                        # turns — so only a respawn clears it. Marked here,
                        # applied by the next send(): a restart with --resume
                        # resets the counter and the conversation carries on.
                        self._respawn_pending = True
                    self._answered = True
                    self.meta.pop("answering", None)
                    self._busy_since = 0.0
                    self._set_state("ready")
                    self._persist()
                    if event.get("subtype") == "success":
                        self._replied()
        finally:
            # Only the *current* process reports; a reader still winding down
            # after stop() must not overwrite the state its replacement set.
            if proc is self.proc:
                was_busy = self.state == "busy"
                self._busy_since = 0.0
                self._permission_queue.clear()
                self._drop_pending_permission()
                if was_busy:
                    # An exit while the user was waiting is a failed turn and
                    # has to say so, with whatever the CLI put on stderr.
                    detail = ""
                    if proc.stderr is not None:
                        try:
                            raw = await asyncio.wait_for(proc.stderr.read(), 2)
                            detail = raw.decode("utf-8", "replace").strip()[-400:]
                        except (asyncio.TimeoutError, ValueError):
                            # Nothing on stderr inside the timeout. The state set below still
                            # reports the failure, just without a detail line.
                            pass
                    self._set_state("error", detail or "The Claude session ended.")
                else:
                    # An exit while idle is just a session that ended.
                    self._set_state("idle")
                self.meta.pop("answering", None)
                self._persist()

    # -- turns -----------------------------------------------------------

    async def send(self, text: str, pictures: list[str] | None = None,
                   by: str = "") -> dict:
        """One turn: the words, the pictures attached to them
        (`chat_pictures` ids), which go in front as image blocks, and the
        person who typed it, for a turn somebody did (`typed_messages`)."""
        text = (text or "").strip()
        pictures = pictures or []
        if pictures and not text:
            text, by = chat_pictures.words_for(len(pictures)), ""
        if not text:
            raise ValueError("empty message")
        if len(text) > MAX_TEXT_CHARS:
            raise ValueError("message too long")
        images = await asyncio.to_thread(chat_pictures.blocks, pictures)
        # Under the swap lock: a send that lands while a resume is half way
        # through its stop-then-start must wait for the swap to finish, or
        # the message goes into whichever process happens to exist mid-swap.
        async with self._swap_lock:
            if self.alive() and self.state == "busy":
                raise RuntimeError("Claude is still answering — stop it first")
            if self.alive() and (self._respawn_pending
                                 or await self._tools_are_back()
                                 or self.model != self._spawned_model
                                 or self._settings_arg()
                                 != self._spawned_settings
                                 or self._mode_arg() != self._spawned_mode):
                # The process no longer matches what the panel wants of it — a
                # model chosen in ⚙ or the picker while it was live, a turn
                # cap only a respawn clears, or house tools switched back on
                # since. All are argv-shaped problems, and
                # the CLI's own store carries the conversation across the
                # restart, exactly as interrupt() already relies on.
                await self.stop()
            if not self.alive():
                await self.start()
            if not self.alive():
                raise RuntimeError(self.error or "the Claude session is not running")
            if self.state == "busy":
                raise RuntimeError("Claude is still answering — stop it first")
            # A new turn: a Stop pressed on an earlier one is not about it.
            self._interrupt_requested = False

            self._emit({"type": "user", "text": text,
                        **({"pictures": pictures} if pictures else {}),
                        **({"by": by, "on": time.strftime("%Y-%m-%d")}
                           if by else {})})
            # The first message after a fallback IS the fresh start the
            # notice promised; from here the conversation on screen is the
            # one the process holds, and the row stops saying otherwise.
            self.meta.pop("context_lost", None)
            self.meta.pop("lost_from", None)
            # Until the answer is written down: a start that reads this
            # back knows brAIn went down in between (`_cut_off`).
            self.meta["answering"] = True
            self._persist()
            payload = json.dumps({
                "type": "user",
                "message": {"role": "user",
                            "content": [*images,
                                        {"type": "text", "text": text}]},
            }) + "\n"
            assert self.proc is not None and self.proc.stdin is not None
            try:
                self.proc.stdin.write(payload.encode())
                await self.proc.stdin.drain()
            except (OSError, ConnectionResetError) as exc:
                self._set_state("error",
                                f"Could not reach the Claude session: {exc}")
                raise RuntimeError(self.error) from exc
            self._busy_since = time.time()
            self._set_state("busy")
            return {"ok": True}

    # -- permissions -----------------------------------------------------

    def _take_permission_request(self, event: dict) -> None:
        """A `can_use_tool` control request: the CLI is asking a person.

        One card at a time: a request that arrives while a card is up waits
        its turn (`_permission_queue`). Tools the CLI runs side by side ask
        at the same moment, and it goes on waiting for an answer to each.
        """
        request = event.get("request") or {}
        request_id = str(event.get("request_id") or "")
        if not request_id:
            return
        if self.pending_permission:
            self._permission_queue.append(event)
            return
        args = request.get("input") if isinstance(request.get("input"), dict) \
            else {}
        # The raw input is kept aside for the allow answer: the CLI
        # validates `updatedInput` against the tool's schema, so the clipped
        # display copy below must never be what goes back.
        self._pending_input = args
        tool = request.get("tool_name") or "tool"
        # AskUserQuestion is a question wearing a permission request's
        # clothes: render the questions, not a JSON blob with an Allow
        # button that would answer them with nothing. A malformed one falls
        # through to the ordinary card, which at least fails loudly.
        questions = question_spec(args) if tool == QUESTION_TOOL else None
        # A discussion asks before it acts on purpose — its ask rules
        # outrank an allow — so neither way of not being asked is offered
        # there: an "always" rule written from a discussion would stop the
        # NEXT ordinary chat asking and leave this one asking anyway.
        discussing = bool(self.finding_ts)
        if questions or discussing:
            self._pending_suggestions = []
        else:
            self._pending_suggestions = permission_updates(
                request.get("permission_suggestions"))
        self.pending_permission = {
            "id": request_id,
            "tool": tool,
            "kind": "question" if questions else "permission",
            "questions": questions or [],
            "summary": "" if questions else tool_summary(tool, args),
            "input": "" if questions else _clip(
                json.dumps(args, ensure_ascii=False, indent=2),
                MAX_RESULT_CHARS),
            # "Always allow this": what the rule would be, in words, and
            # how long it lasts. Empty when the CLI suggested nothing this
            # panel will hand back.
            "always": suggestion_label(self._pending_suggestions),
            "always_until": suggestion_reach(self._pending_suggestions),
            # "Stop asking": the switch in ⚙, offered where it would change
            # something — not in a discussion (which names its own mode)
            # and not where this process is already acting without asking
            # (a card there is a rule or a safety check of the CLI's own).
            "stop_asking": not questions and not discussing
            and self._spawned_mode != permission_mode.CHAT_BYPASS,
        }
        # Live-only: the answered question's tool result is the transcript.
        self._emit({"type": "permission", **self.pending_permission},
                   keep=False)
        # A card in a conversation nobody is looking at would sit there and
        # time itself out in silence, so the registry gets told twice: once
        # for the badge on the row, once for the toast on the attached view.
        self._changed()
        self._asked()
        self._permission_timer = asyncio.create_task(
            self._permission_expiry(request_id))

    async def _permission_expiry(self, request_id: str) -> None:
        await asyncio.sleep(PERMISSION_TIMEOUT)
        if self.pending_permission \
                and self.pending_permission.get("id") == request_id:
            try:
                await self.respond_permission(request_id, False, timed_out=True)
            except (ValueError, RuntimeError):
                # Answered or died in the same instant — either way the
                # question is no longer waiting.
                pass

    async def respond_permission(self, request_id: str, allow: bool,
                                 timed_out: bool = False,
                                 answers: dict | None = None,
                                 always: bool = False) -> dict:
        """Answer the pending approval, on the wire the CLI asked on.

        An allow hands back the tool's own input untouched; a deny carries
        a sentence the model reads, phrased so the eventual tool_result
        matches ``_DENIED_RE`` and renders amber rather than as a crash.

        A question card is the same wire with one addition: the person's
        ``answers`` (question text → answer string, multi-select
        comma-separated) go back inside ``updatedInput``, which is where the
        CLI's own permission component puts them. Allowing a question with
        no answers is refused here rather than sent — that is the exact
        empty answer sheet this card exists to prevent.

        ``always`` is "Always allow this": the same allow, carrying the
        CLI's own suggestions back as ``updatedPermissions`` — the shape its
        SDK's permission result takes (`{behavior, updatedInput,
        updatedPermissions}`). Only what the CLI offered and
        `permission_updates` kept is ever sent; there is nothing to send
        on a request that offered none, and that is refused rather than
        silently downgraded to "once".
        """
        pending = self.pending_permission
        if not pending or pending.get("id") != request_id:
            raise ValueError("that request is no longer waiting")
        if not self.alive():
            self._drop_pending_permission()
            raise RuntimeError("the Claude session is not running")
        is_question = pending.get("kind") == "question"
        if allow and is_question:
            clean = {str(k): str(v) for k, v in (answers or {}).items()
                     if str(k).strip() and str(v).strip()}
            if not clean:
                raise ValueError("answer the questions first")
            answer: dict = {"behavior": "allow",
                            "updatedInput": {**self._pending_input,
                                             "answers": clean}}
        elif allow and always:
            if not self._pending_suggestions:
                raise ValueError("nothing to always allow")
            answer = {"behavior": "allow",
                      "updatedInput": self._pending_input,
                      "updatedPermissions": list(self._pending_suggestions)}
        elif allow:
            answer = {"behavior": "allow",
                      "updatedInput": self._pending_input}
        elif is_question:
            who = ("Nobody was there to answer"
                   if timed_out else "The person watching the chat")
            answer = {"behavior": "deny", "message":
                      f"{who} declined to answer the questions — carry on "
                      "with your best judgement instead of asking again."}
        else:
            who = ("Nobody answered the approval request in time"
                   if timed_out else "The person watching the chat declined")
            answer = {"behavior": "deny", "message":
                      f"{who} — Claude requested permissions to use "
                      f"{pending.get('tool') or 'this tool'} and it was "
                      "not granted."}
        payload = json.dumps({
            "type": "control_response",
            "response": {"subtype": "success", "request_id": request_id,
                         "response": answer},
        }) + "\n"
        try:
            assert self.proc is not None and self.proc.stdin is not None
            self.proc.stdin.write(payload.encode())
            await self.proc.stdin.drain()
        except (OSError, ConnectionResetError, AssertionError) as exc:
            self._drop_pending_permission()
            raise RuntimeError(f"could not reach the Claude session: {exc}") \
                from exc
        self._drop_pending_permission(answered=True, allowed=allow,
                                      always=bool(allow and always))
        return {"ok": True, "id": request_id, "allow": allow,
                "always": bool(allow and always)}

    def _refuse_control(self, event: dict) -> None:
        """Decline a control request this panel does not implement.

        The error goes back on the wire so the CLI can fail that one
        feature and carry on with the turn — the alternative is a request
        that never resolves, which from the chat looks like Claude thinking
        forever. Best effort: if the pipe is gone the process is too, and
        the read loop is about to notice.
        """
        request_id = event.get("request_id")
        if not request_id or self.proc is None or self.proc.stdin is None:
            return
        subtype = str((event.get("request") or {}).get("subtype") or "unknown")
        try:
            self.proc.stdin.write((json.dumps({
                "type": "control_response",
                "response": {"subtype": "error", "request_id": request_id,
                             "error": "the brAIn chat does not support "
                                      f"'{subtype}' requests"},
            }) + "\n").encode())
        except (OSError, ConnectionResetError):
            # The pipe is gone, so the process is too — the read loop is
            # about to notice and set the state; nothing to add here.
            pass

    def _drop_pending_permission(self, answered: bool = False,
                                 allowed: bool = False,
                                 always: bool = False) -> None:
        """Clear the card everywhere a viewer might still be holding it,
        and put up the next one that is waiting."""
        timer, self._permission_timer = self._permission_timer, None
        if timer is not None:
            try:
                if timer is not asyncio.current_task():
                    timer.cancel()
            except RuntimeError:
                # No running loop (a synchronous caller in a test): the
                # timer never started ticking anywhere it could fire.
                timer.cancel()
        pending, self.pending_permission = self.pending_permission, None
        self._pending_input = {}
        self._pending_suggestions = []
        if pending:
            self._emit({"type": "permission_done", "id": pending.get("id"),
                        "answered": answered, "allow": allowed,
                        "always": always}, keep=False)
            self._changed()
        if self._permission_queue:
            self._take_permission_request(self._permission_queue.pop(0))

    async def interrupt(self) -> dict:
        """Politely, then not.

        The control request is what a current CLI answers; older ones ignore
        it silently, which is indistinguishable from "still thinking". So the
        grace period is short and the fallback is unconditional — and because
        the CLI persists the conversation itself, respawning with --resume
        picks it back up where the last completed turn left it.
        """
        async with self._swap_lock:
            if not self.alive():
                return {"ok": True, "method": "none"}
            if self.state == "busy":
                self._interrupt_requested = True
            try:
                assert self.proc is not None and self.proc.stdin is not None
                self.proc.stdin.write((json.dumps({
                    "type": "control_request",
                    "request_id": f"int-{int(time.time() * 1000)}",
                    "request": {"subtype": "interrupt"},
                }) + "\n").encode())
                await self.proc.stdin.drain()
            except (OSError, ConnectionResetError, AssertionError):
                # The pipe is already closed, so the interrupt cannot be
                # delivered — which is what the kill-and-resume below exists
                # for.
                pass
            deadline = time.time() + INTERRUPT_GRACE
            while time.time() < deadline:
                if self.state != "busy":
                    return {"ok": True, "method": "interrupt"}
                await asyncio.sleep(0.2)
            await self.stop()
            self._emit({"type": "notice", "text": "Stopped."})
            await self.start()
            return {"ok": True, "method": "restart"}

    async def stop(self) -> None:
        proc, self.proc = self.proc, None
        # A question the killed process asked can never be answered now.
        self._permission_queue.clear()
        self._drop_pending_permission()
        if self._reader:
            self._reader.cancel()
            self._reader = None
        if proc is not None and proc.returncode is None:
            try:
                proc.kill()
                await proc.wait()
            except (OSError, ProcessLookupError):
                # The process ended between the check and the kill. That is the
                # outcome being asked for.
                pass
        self._busy_since = 0.0
        if self.meta.pop("answering", None):
            # Stopped mid-answer: what was said so far is what there is.
            self._persist()
        self._set_state("idle")

    async def handoff(self) -> dict:
        """Release this conversation so the classic terminal can take it up.

        Claude Code stores the conversation itself and resumes it by id, so
        "continue in the terminal" is just `claude --resume <id>` in the same
        project directory. Two things have to be true first, and this does
        both: the id has to be known to the person typing it, and *we* have
        to stop holding the session open.
        """
        async with self._swap_lock:
            session_id = self.session_id
            cwd = self.info.get("cwd") or WORK_DIR
            await self.stop()
        opened = (await asyncio.to_thread(_open_in_terminal, session_id)
                  if session_id else False)
        return {
            "ok": True,
            "session_id": session_id,
            "cwd": cwd,
            "opened": opened,
            "command": f"claude --resume {session_id}" if session_id else "claude",
        }

    async def resume(self, session_id: str, replay: list[dict],
                     spawn: bool = True) -> dict:
        """Take up an existing conversation — including one from the terminal.

        This is what makes the two faces interchangeable rather than merely
        adjacent. Claude Code holds the conversation and resumes it by id;
        ``replay`` is its stored transcript rendered into our event shapes,
        so the pane shows what was said instead of an empty box promising
        that Claude remembers.

        Refused mid-answer — switching conversations would kill the answer
        being written, and losing it silently is worse than being told to
        stop it first. Serialized by the swap lock besides: two clicks in
        quick succession run whole and in order, so the second one lands on
        a settled session instead of shooting the first one's spawn — which
        used to end with a fresh, invisible conversation wearing the second
        one's transcript.

        ``spawn=False`` opens it to be READ: the transcript is on screen and
        the session is pointed at the conversation, but no process starts
        until something is sent — `send` already starts a stopped session
        with ``--resume``. Opening an old chat to look at it used to cost a
        Claude process, which is a lot to pay for scrolling. ``resumed`` is
        then None, because whether the CLI still holds the conversation is
        only learned by asking it, and that is the first message's job.
        """
        if not session_id:
            raise ValueError("no conversation given")
        if not safe_id(session_id):
            # It becomes a transcript's filename, and an id that is not an
            # id names no conversation the CLI could resume either.
            raise ValueError("that is not a conversation id")
        async with self._swap_lock:
            if self.state == "busy":
                raise RuntimeError("Claude is still answering — stop it first")
            await self.stop()
            self.session_id = session_id
            self.info = {}
            self.context = {}
            self.events = []
            self.meta = {}
            # What the conversation was about, if we kept it: a discussion
            # reopened from the rail after a restart is still a discussion,
            # with its subject on its cards and its acting tools asking.
            before = _clean_meta(_kept(session_id).get("meta"))
            # And who typed what, which Claude Code's own copy does not say.
            typed = {e.get("text"): {"by": e["by"], "on": e["on"]}
                     for e in typed_messages(session_id)}
            self.about(before.get("finding_ts") or 0)
            self._seq = 0
            # Live viewers repaint from here: clear first, then the history.
            self._emit({"type": "cleared"}, keep=False)
            for event in replay:
                self._emit({**event, **(typed.get(event.get("text"), {})
                                        if event.get("type") == "user" else {})})
            if not replay:
                self._emit({"type": "notice", "text":
                            "Claude has this conversation's history — this "
                            "pane starts from here."})
            if before.get("answering"):
                self._emit({"type": "notice", "text": CUT_OFF})
            self._persist()
            if not spawn:
                self.resume_fell_back = False
                if self.state != "idle":
                    self._set_state("idle")
                return {"ok": True, "session_id": self.session_id,
                        "resumed": None, "events": len(replay)}
            await self.start()
            # start() may have discovered the CLI no longer holds this
            # conversation and opened a fresh session instead. Saying so is
            # the difference between "carrying on" and a pane that only looks
            # like it is.
            return {"ok": True, "session_id": self.session_id,
                    "resumed": not self.resume_fell_back, "events": len(replay)}

    async def set_model(self, model: str) -> dict:
        """Point the session at a different model, keeping the conversation.

        The model is an argv flag, so a live process keeps the one it was
        started with — changing it means a restart. The conversation
        survives because the CLI persisted it and the respawn carries
        ``--resume``; the same trick interrupt() already relies on.

        Refused mid-answer, because a restart now would lose the answer
        being written — and this is the one refusal the registry does not
        make go away, because it is about THIS conversation rather than
        about which one you are looking at. So the sentence says which
        conversation is busy and offers the thing that now works: leave it
        writing and go and talk somewhere else.
        """
        model = (model or "").strip()
        async with self._swap_lock:
            if self.state == "busy":
                raise RuntimeError(
                    "this conversation is still being answered — the model "
                    "is a restart, and a restart now would lose it. Stop it, "
                    "or switch to another chat and pick the model there.")
            self.model = model
            # The label rides back on every answer, because the meta line is
            # the only confirmation a pick landed and the event that would
            # refresh it (init → info) does not arrive until the NEXT message
            # — a restarted `--resume` process says nothing until it is
            # spoken to. Waiting for it is how the picker looked like it did
            # nothing.
            label = pretty_model(model)
            if not self.alive():
                # Nothing running: the next spawn simply takes the new flag.
                return {"ok": True, "model": model, "model_label": label,
                        "restarted": False}
            if model == self._spawned_model:
                # Compared against what the process actually runs, never
                # against `self.model` — the server refreshes that from
                # settings on every request, so a ⚙ edit made it agree with a
                # pick the live process had never seen, and the picker
                # answered "already that model" about a session still running
                # the old one.
                return {"ok": True, "model": model, "model_label": label,
                        "restarted": False}
            await self.stop()
            await self.start()
            return {"ok": True, "model": model, "model_label": label,
                    "restarted": True}

    async def reset(self, finding_ts: int = 0, spawn: bool = True) -> dict:
        """Start a genuinely new conversation.

        Drops the resume id as well as the transcript — keeping the id would
        make "New chat" mean "same conversation, blank screen", which is the
        one thing it must not mean. ``finding_ts`` makes it a discussion of
        that finding from its first spawn, which is the only moment the
        ask rules can reach the process without a restart.
        """
        async with self._swap_lock:
            await self.stop()
            self.session_id = None
            self.events = []
            self.info = {}
            self.context = {}
            self.meta = {}
            self.about(finding_ts)
            self._seq = 0
            self._persist()
            self._emit({"type": "cleared"}, keep=False)
            if spawn:
                await self.start()
            return {"ok": True, "session_id": self.session_id,
                    "key": self.key}


# ---------------------------------------------------------------------------
# Normalising the CLI's stream into something a browser can render
# ---------------------------------------------------------------------------

def _reclassified(events: list[dict]) -> list[dict]:
    """A saved scrollback with the CLI's injected turns taken out of `user`.

    A transcript written before `conversations.injected_events` existed
    holds a background task's notification as a `user` bubble — the replay
    put it there — and it would go on rendering as something the person
    typed for as long as the file lives. Read through the same classifier
    the replay now uses, so an old file and a new one say the same thing.
    """
    out = []
    for event in events:
        if event.get("type") == "user":
            injected = conversations.injected_events(str(event.get("text") or ""))
            if injected is not None:
                out.extend({**e, "seq": event.get("seq")} if "seq" in event
                           else e for e in injected)
                continue
        out.append(event)
    return out


# The CLI's own word for a turn that was stopped rather than one that
# failed (2.1.293 classifies both as not-an-error itself). A result carrying
# one is a Stop, whoever asked for it.
ABORTED_REASONS = frozenset({"aborted_streaming", "aborted_tools"})


def _was_stopped(event: dict, interrupted: bool) -> bool:
    """Whether an error result is the turn a Stop ended.

    `error_during_execution` is what the CLI closes an interrupted turn
    with, and also what it closes a turn that broke with — so the subtype
    alone cannot say, and reading every one as a failure is how a person
    pressing Stop on their own chat reached the run journal as an `error`.
    Either the session asked for this interrupt, or the CLI says the turn
    was aborted; anything else is still a failure.
    """
    if event.get("subtype") != "error_during_execution":
        return False
    return interrupted or event.get("terminal_reason") in ABORTED_REASONS


def _normalise(event: dict, interrupted: bool = False,
               model: str = "") -> list[dict]:
    """Turn one stream-json event into zero or more transcript events.

    Everything that knows the CLI's wire shape is here (the control channel
    — permission requests and their answers — is the one exception, handled
    in the read loop because it is state, not transcript). The panel only
    ever sees: text, text_delta, thinking, thinking_delta, tool,
    tool_result, background, result, notice.
    """
    etype = event.get("type")

    if etype == "stream_event":
        delta = (event.get("event") or {}).get("delta") or {}
        if delta.get("type") == "text_delta" and delta.get("text"):
            # Not kept: the assistant event that follows carries the whole
            # block, so keeping deltas too would double every answer in the
            # transcript a reload repaints.
            return [{"type": "text_delta", "text": delta["text"], "_keep": False}]
        if delta.get("type") == "thinking_delta" and delta.get("thinking"):
            # Same contract as text deltas — live-only, sealed by the
            # assistant event's whole thinking block. Dropping these was
            # most of "the chat doesn't show thinking": the block only
            # arrives when the message closes, so a long think was minutes
            # of dots followed by reasoning delivered after its conclusion.
            return [{"type": "thinking_delta", "text": delta["thinking"],
                     "_keep": False}]
        return []

    if etype == "assistant":
        if event.get("error") == "authentication_failed":
            # "Not logged in · Please run /login", as if Claude had answered.
            # The result that follows says it, with the button that fixes it.
            return []
        out = []
        for block in (event.get("message") or {}).get("content") or []:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text" and block.get("text"):
                # The conversation's own words are drawn whole, never cut
                # for the screen (`conversations._speech` — the replay's
                # rule, so a live answer and the same answer reloaded agree).
                out.append({"type": "text", "text": conversations._speech(block["text"])})
            elif btype == "thinking" and block.get("thinking"):
                out.append({"type": "thinking",
                            "text": conversations._speech(block["thinking"])})
            elif btype == "tool_use":
                args = block.get("input") if isinstance(block.get("input"), dict) else {}
                # The one tool call that is a message to the person rather
                # than work: it renders as the buttons it offered, and the
                # tool chip would be a second thing on screen for one call.
                # `finding_ts` is stamped by the read loop, which is the half
                # that knows what the conversation is about.
                options = resolution_offer(block.get("name") or "", args)
                if options:
                    out.append({"type": "resolutions",
                                "id": block.get("id") or "",
                                "options": options})
                    continue
                out.append({
                    "type": "tool",
                    "id": block.get("id") or "",
                    "name": block.get("name") or "tool",
                    "summary": tool_summary(block.get("name") or "", args),
                    "input": _clip(json.dumps(args, ensure_ascii=False, indent=2),
                                   MAX_RESULT_CHARS),
                })
        return out

    if etype == "user":
        # A "user" event coming *from* the CLI is a tool result being fed
        # back, or a turn the CLI injected itself (a background task
        # finishing) — never something the person typed, which `send`
        # emits on its own.
        content = (event.get("message") or {}).get("content")
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        out = []
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                out.extend(conversations.injected_events(
                    block.get("text") or "") or [])
                continue
            if block.get("type") != "tool_result":
                continue
            content = block.get("content")
            if isinstance(content, list):
                text = "\n".join(
                    part.get("text", "") for part in content
                    if isinstance(part, dict) and part.get("type") == "text")
            else:
                text = content if isinstance(content, str) else ""
            failed = bool(block.get("is_error"))
            out.append({
                "type": "tool_result",
                "id": block.get("tool_use_id") or "",
                "ok": not failed,
                "denied": failed and bool(_DENIED_RE.search(text)),
                "text": _clip(text, MAX_RESULT_CHARS),
            })
        return out

    if etype == "result":
        duration = event.get("duration_ms")
        turns = event.get("num_turns")
        # What the turn spent, on every ending: one that was stopped or
        # failed spent it too. The model is the session's own.
        spent = {
            "duration_s": duration / 1000
            if isinstance(duration, (int, float)) else None,
            "turns": turns if isinstance(turns, int) else None,
            "tokens": usage_store.tokens_from_meta(event),
            "model": model}
        if event.get("is_error") and _was_stopped(event, interrupted):
            journal.record("chat", "stopped", **spent)
            return [{"type": "notice", "text": "Stopped."}]
        if event.get("is_error"):
            text = _error_text(event)
            outcome = journal.classify({"ok": False, "error": text})
            journal.record("chat", outcome, error=text, **spent)
            if outcome == "rate_limited":
                return [{"type": "notice", "text": journal.resting_text(
                    text, or_else=f"Claude said: {text}")}]
            if outcome == "auth":
                return [{"type": "notice", "level": "error", "sign_in": True,
                         "text": SIGN_IN_NEEDED}]
            return [{"type": "notice", "level": "error", "text": text}]
        journal.record("chat", "ok", **spent)
        return [{
            "type": "result",
            "duration_ms": duration,
            "cost_usd": event.get("total_cost_usd"),
            "turns": turns,
            "_keep": False,
        }]

    return []


# There is one place to sign in, and the page draws a button to it under this.
SIGN_IN_NEEDED = ("brAIn is not signed in to Claude, so it could not answer. "
                  "Sign in, then send your message again.")


def _session_info(event: dict) -> dict:
    """The four facts about a session that the panel has a use for.

    ``cwd`` matters more than it looks: Claude Code files conversations by
    working directory (``~/.claude/projects/<escaped-cwd>/``), and
    ``claude --resume`` only lists the ones belonging to the directory you
    are standing in. If this and the terminal's cwd ever diverge, the chat's
    conversations become unreachable from the terminal — so it is shown
    rather than assumed.

    ``api_key_source`` is the CLI's own answer to "is anyone being billed
    per token". On a subscription it is "none", and a dollar figure would be
    a number that looks like money and isn't.
    """
    return {
        "model": event.get("model") or "",
        "model_label": pretty_model(event.get("model") or ""),
        "cwd": event.get("cwd") or "",
        "version": event.get("claude_code_version") or "",
        "api_key_source": event.get("apiKeySource") or "none",
    }


def _error_text(event: dict) -> str:
    subtype = event.get("subtype") or ""
    if subtype == "error_max_turns":
        # Rare now that the chat passes no cap of its own (an opt-in env
        # var, or an older CLI's own ceiling). No setting is named.
        return ("Claude reached a session turn limit. Your next message "
                "restarts the session and the conversation carries on.")
    result = event.get("result")
    if isinstance(result, str) and result.strip():
        return _clip(result.strip(), 1000)
    return subtype or "The turn ended with an error."


# ---------------------------------------------------------------------------
# Handing a conversation to the classic terminal
# ---------------------------------------------------------------------------

HANDOFF_FILE = os.environ.get("BRAIN_TERMINAL_HANDOFF",
                              "/data/terminal-handoff.json")
TMUX_SESSION = os.environ.get("BRAIN_TMUX_SESSION", "claude")
# The tmux server ttyd attaches to (run.sh names it and passes it to ttyd's
# tmux with -S). Empty outside the add-on: tmux's own default then.
TMUX_SOCKET = os.environ.get("BRAIN_TMUX_SOCKET", "")
# The `claude` user run.sh creates (UID 1000), which is who Claude Code in
# the terminal — and so the reader of a handoff file — runs as.
CLAUDE_UID = int(os.environ.get("BRAIN_CLAUDE_UID", "1000"))
CLAUDE_GID = int(os.environ.get("BRAIN_CLAUDE_GID", "1000"))
TERMINAL_START = os.environ.get("BRAIN_TERMINAL_START",
                                "/usr/local/bin/brain-terminal-start")


# The longest first message a window may be opened with. A card's context is
# a few hundred characters; this keeps a pasted log from becoming an argv.
TERMINAL_PROMPT_MAX = 6000


# The tmux session ttyd shows when Claude is not launched on its own
# (`auto_launch_claude: false`): the session picker. run.sh exports which one
# ttyd attaches to as BRAIN_TMUX_SESSION; the picker's is looked for as well,
# so Ask opens a window wherever the person is actually looking.
PICKER_SESSION = "claude-picker"
# Whether the panel may START the terminal's tmux session when none exists
# yet. Only run.sh says yes (the add-on, where ttyd attaches to that session
# with `new-session -A`); anywhere else — a developer machine, a test — an
# absent session means the handoff file waits for the terminal's first
# launch, which is what it always did.
TERMINAL_CREATE = os.environ.get("BRAIN_TERMINAL_CREATE") == "1"
# A brAIn window is tagged with tmux user options, so the panel can tell
# its windows from somebody's own shell: which conversation it resumed (if
# any) and the request that opened it.
WINDOW_SESSION_OPT = "@brain_session"
WINDOW_NONCE_OPT = "@brain_nonce"
# Set by brain-terminal-start on the window it runs in (the terminal's own
# windows: the one ttyd starts, the picker's), so a window brAIn did not
# start — a person's own shell — is never listed, retagged or released,
# whatever tag somebody put on it (#1915 review). Only root reaches this
# tmux server, so only the start script and the panel can set it.
WINDOW_START_OPT = "@brain_start"
# A terminal window nobody has typed into or read output from for this long
# is idle, and may be closed when memory is short or a person's own cap is
# reached — after every idle chat process, and never a window brAIn did not
# open. Claude Code keeps the conversation; the list reopens it.
TERMINAL_IDLE_S = float(os.environ.get("BRAIN_TERMINAL_IDLE_S", "900"))
TERMINAL_HOLDS = ("This conversation is open in the terminal. Switch to the "
                  "terminal to carry on there — Claude Code runs one process "
                  "per conversation, and a second one would fork it.")
_WINDOW_FIELDS = ("#{session_name}\t#{window_id}\t#{window_index}\t"
                  "#{" + WINDOW_SESSION_OPT + "}\t#{" + WINDOW_NONCE_OPT
                  + "}\t#{window_active}\t#{window_activity}\t"
                  "#{pane_current_command}\t#{" + WINDOW_START_OPT + "}")


def _tmux(args: list[str], timeout: float = 5) -> subprocess.CompletedProcess | None:
    """One tmux command on the terminal's server; None when it could not run."""
    try:
        return subprocess.run(_tmux_argv() + args, capture_output=True,
                              text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None


def _tmux_sessions() -> list[str]:
    proc = _tmux(["list-sessions", "-F", "#{session_name}"])
    if proc is None or proc.returncode != 0:
        return []
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def _tmux_target() -> str | None:
    """The tmux session a new window should open in: the one ttyd attaches
    to, else the picker's, else the plain one — whichever exists."""
    sessions = _tmux_sessions()
    for name in (TMUX_SESSION, PICKER_SESSION, "claude"):
        if name in sessions:
            return name
    return None


def terminal_windows() -> list[dict]:
    """brAIn's windows in the terminal, read off tmux itself.

    Windows brAIn opened (they carry a nonce, ``own``) and the terminal's
    own windows that brain-terminal-start runs in (``WINDOW_START_OPT``) and
    tagged with the conversation they hold (``session_id``; the terminal's
    SessionStart hook retags them on a /resume or /clear,
    `tag_terminal_pane`): the terminal's first window, which ttyd starts, is
    one of those, and was invisible here, so the chat resumed its
    conversation beside it (#1915). A window with neither mark — somebody's
    own shell — is never listed, whatever tag it carries. Only ``own``
    windows are ever closed or counted against a cap.
    """
    proc = _tmux(["list-windows", "-a", "-F", _WINDOW_FIELDS])
    if proc is None or proc.returncode != 0:
        return []
    out = []
    now = time.time()
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        started = len(parts) > 8 and parts[8] == "1"
        if len(parts) < 8 or not (parts[4] or (started and safe_id(parts[3]))):
            continue
        try:
            activity = float(parts[6] or 0)
        except ValueError:
            activity = 0.0
        sid = parts[3] if safe_id(parts[3]) else ""
        out.append({"tmux_session": parts[0], "window_id": parts[1],
                    "index": parts[2], "session_id": sid, "nonce": parts[4],
                    "own": bool(parts[4]),
                    "active": parts[5] == "1", "activity": activity,
                    "idle_s": max(0.0, now - activity) if activity else 0.0,
                    "command": parts[7]})
    return out


def terminal_holds(session_id: str) -> dict | None:
    """The terminal window running this conversation, if one is."""
    if not session_id:
        return None
    return next((w for w in terminal_windows()
                 if w["session_id"] == session_id), None)


def select_terminal_window(window_id: str) -> bool:
    """Bring one of brAIn's windows to the front of its tmux session."""
    if not re.fullmatch(r"@\d+", window_id or ""):
        return False
    if not any(w["window_id"] == window_id for w in terminal_windows()):
        return False
    proc = _tmux(["select-window", "-t", window_id])
    return proc is not None and proc.returncode == 0


def close_terminal_window(window_id: str) -> bool:
    """Close one of brAIn's windows (never anybody else's)."""
    if not any(w["window_id"] == window_id and w["own"]
               for w in terminal_windows()):
        return False
    proc = _tmux(["kill-window", "-t", window_id])
    return proc is not None and proc.returncode == 0


# How long a terminal window must have printed nothing before the chat may
# take its conversation back (`release_terminal_window`): tmux cannot see
# whether Claude is mid-answer, and output is the sign it is.
RELEASE_IDLE_S = float(os.environ.get("BRAIN_TERMINAL_RELEASE_IDLE_S", "5"))
TERMINAL_BUSY = ("The terminal is still answering in this conversation. Let it "
                 "finish there, then switch.")


TERMINAL_TAKE_BACK = ("This conversation is open in the terminal. Carry it on "
                      "here and end it there? Anything typed but not sent in "
                      "the terminal, or waiting there for your OK, is lost.")


def release_terminal_window(window: dict) -> bool:
    """Hand a conversation back from the terminal to the chat: the mirror
    of `handoff`, which stops the chat's process before the terminal
    resumes it. The Claude in that window is ended and a fresh terminal
    session starts in its place (`brain-terminal-start --no-handoff`), so
    the window stays and one conversation never has two processes (#1915).

    Only ever after the person said yes to `TERMINAL_TAKE_BACK` (the
    caller's job): a quiet window may still hold a draft or an approval
    waiting, which tmux cannot tell from an idle prompt. Refused (False)
    while the window is still printing, and for any window that is not
    one brAIn opened or started (re-read here, never trusted from the
    caller)."""
    if float(window.get("idle_s") or 0) < RELEASE_IDLE_S:
        return False
    window_id = str(window.get("window_id") or "")
    if not re.fullmatch(r"@\d+", window_id):
        return False
    if not any(w["window_id"] == window_id for w in terminal_windows()):
        return False
    _tmux(["set-option", "-w", "-u", "-t", window_id, WINDOW_SESSION_OPT])
    proc = _tmux(["respawn-pane", "-k", "-t", window_id, "-c", WORK_DIR,
                  TERMINAL_START, "--no-handoff"], timeout=10)
    return proc is not None and proc.returncode == 0


def tag_terminal_pane(pane: str, session_id: str) -> bool:
    """Record which conversation the Claude in one terminal pane holds, as
    the terminal's SessionStart hook reports it (a /resume or /clear inside
    the CLI changes it). Only a pane on the terminal's own server."""
    if not re.fullmatch(r"%\d+", pane or "") or not safe_id(session_id):
        return False
    proc = _tmux(["display-message", "-p", "-t", pane,
                  "#{window_id}\t#{" + WINDOW_START_OPT + "}"])
    window, _, started = (proc.stdout.strip() if proc is not None
                          and proc.returncode == 0 else "").partition("\t")
    # Only a window brain-terminal-start runs in: a key holder must not be
    # able to make somebody's own shell look like a conversation's window.
    if not re.fullmatch(r"@\d+", window) or started != "1":
        return False
    proc = _tmux(["set-option", "-w", "-t", window, WINDOW_SESSION_OPT,
                  session_id])
    return proc is not None and proc.returncode == 0


def handoff_path(nonce: str) -> Path:
    """Where ONE request's handoff lives: beside the old fixed file."""
    return Path(HANDOFF_FILE).with_name(f"terminal-handoff-{nonce}.json")


def _open_in_terminal(session_id: str = "", prompt: str = "") -> bool:
    """Open a conversation in the terminal — or bring it forward if a window
    already holds it.

    **One file per request** (``terminal-handoff-<nonce>.json``), handed to
    the new window as ``brain-terminal-start --handoff <path>`` and read and
    deleted by that window alone. A single fixed file was a race: two Asks
    in quick succession wrote over each other, and the second window opened
    on the first one's words or on nothing. When no window can be opened
    (no terminal yet), the request's file becomes the old fixed one, which
    the terminal's first launch reads — the contract it always had.

    **A conversation is in one window at most**: an id a brAIn window
    already resumed is selected, never ``--resume``d a second time beside
    it. The window is tagged with tmux user options (the conversation and
    the request's nonce), which is how the panel lists and counts brAIn's
    windows without touching anybody's own shell.

    Returns whether a window was opened or selected. Best effort throughout:
    the file alone is enough to be correct, just not instant.
    """
    if session_id:
        held = terminal_holds(session_id)
        if held is not None:
            _LAST_HANDOFF.clear()
            _LAST_HANDOFF.update({"session_id": session_id,
                                  "ts": int(time.time())})
            return select_terminal_window(held["window_id"])
        conversations.restore_archived(WORK_DIR, session_id)
    stamp = int(time.time())
    nonce = uuid.uuid4().hex[:16]
    record = {"ts": stamp, "nonce": nonce}
    if session_id:
        record["session_id"] = session_id
    if prompt:
        # Base64 so the words survive the shell's reading of the file: the
        # terminal hands them to the CLI as its first message, never runs them.
        text = str(prompt)[:TERMINAL_PROMPT_MAX]
        record["prompt_b64"] = base64.b64encode(
            text.encode("utf-8")).decode("ascii")
    payload = json.dumps(record)
    _LAST_HANDOFF.clear()
    if session_id:
        _LAST_HANDOFF.update({"session_id": session_id, "ts": stamp})
    path = handoff_path(nonce)
    try:
        atomic_write.write_text(path, payload, mode=0o600)
        # The terminal runs as the claude user and this file is written by
        # the panel, which is root — so hand it over rather than opening it
        # up. Unlinking is governed by the directory, which the claude user
        # already owns.
        try:
            os.chown(path, CLAUDE_UID, CLAUDE_GID)
            os.chmod(path, 0o600)
        except OSError:
            # Best effort: an unreadable handoff file costs the terminal its
            # `--resume`, and the session id is still in the transcript.
            pass
    except OSError:
        return False

    command = [TERMINAL_START, "--handoff", str(path)]
    target = _tmux_target()
    if target is not None:
        proc = _tmux(["new-window", "-P", "-F", "#{window_id}", "-t",
                      target, "-c", WORK_DIR] + command, timeout=10)
    elif TERMINAL_CREATE:
        proc = _tmux(["new-session", "-d", "-P", "-F", "#{window_id}", "-s",
                      TMUX_SESSION, "-c", WORK_DIR] + command, timeout=10)
    else:
        proc = None
    window = (proc.stdout.strip() if proc is not None
              and proc.returncode == 0 else "")
    if not window:
        # Nothing opened: the request waits where the terminal's first
        # launch looks, which is the one place a fixed name is right.
        try:
            os.replace(path, HANDOFF_FILE)
        except OSError:
            # The request's own file is still there; the panel's copy of
            # the handoff (_LAST_HANDOFF) answers adopt either way.
            pass
        return False
    _tmux(["set-option", "-w", "-t", window, WINDOW_NONCE_OPT, nonce])
    if session_id:
        _tmux(["set-option", "-w", "-t", window, WINDOW_SESSION_OPT,
               session_id])
    return True


# The panel's own copy of the last handoff. The file is the terminal's
# instruction and `brain-terminal-start` DELETES it when it takes it up —
# which is the ordinary case, the window opening on the press — so by the
# time somebody switches back the file is usually gone and "which
# conversation did we hand over" would have no answer. In memory, because
# it is only a tie-break over the transcripts' own times: a restart loses
# it and adopt falls back to the newest of your conversations, which is
# what it always did.
_LAST_HANDOFF: dict = {}


def read_handoff() -> dict:
    """The last handoff record: which conversation the chat gave the
    terminal, and when. ``{}`` when there is none or it cannot be read."""
    try:
        data = json.loads(Path(HANDOFF_FILE).read_text("utf-8"))
    except (OSError, ValueError):
        data = dict(_LAST_HANDOFF)
    if not isinstance(data, dict):
        return {}
    sid = data.get("session_id")
    try:
        ts = float(data.get("ts") or 0)
    except (TypeError, ValueError):
        ts = 0.0
    return {"session_id": sid, "ts": ts} if isinstance(sid, str) \
        and safe_id(sid) else {}


def pick_adopted(rows: list[dict], handoff: dict,
                 held_elsewhere: set) -> dict | None:
    """Which of a person's conversations the classic terminal was last on.

    Pure over three answers, because "the newest one" — what adopt used to
    take — is the wrong question twice over. A chat still answering in the
    background is by construction recently written, so it beat the
    terminal's conversation and was resumed a SECOND time beside the
    session already holding it: two `claude --resume` processes appending
    to one conversation and two rows under one id. And the newest one is
    only evidence; the handoff record is the fact.

    So: anything a chat session in the registry holds (other than the
    attached one) is not the terminal's and is left out; of what is left,
    one written to AFTER the handoff is what the terminal has been doing
    since (the handed conversation continued, or a new one started there);
    with nothing written since, the terminal is still on the conversation
    it was handed. With no handoff record at all — the classic terminal
    opened directly — the newest one is the only evidence there is.
    ``rows`` is `conversations.listing`'s, newest first.
    """
    rows = [r for r in rows if r.get("id") and r["id"] not in held_elsewhere]
    if not rows:
        return None
    handed = handoff.get("session_id") or ""
    if handed:
        since = [r for r in rows
                 if float(r.get("modified") or 0) > float(handoff.get("ts") or 0)]
        if since:
            return since[0]
        mine = next((r for r in rows if r["id"] == handed), None)
        if mine is not None:
            return mine
    return rows[0]


def _tmux_argv() -> list[str]:
    """tmux, on the server ttyd attaches to.

    ttyd runs as root and starts its tmux as root, on the socket run.sh
    names (``BRAIN_TMUX_SOCKET``, root's default path); the panel is root
    too and runs tmux as itself on that same socket. It used to drop to the
    claude user first, on the belief that the terminal's server was that
    user's: it never was, so every window Continue in the terminal opened
    went to a second server (/tmp/tmux-1000/default) with its own session
    called "claude", and the terminal tab never showed it. What runs INSIDE
    a window is unchanged: brain-terminal-start runs claude-run, which drops
    to the claude user itself, exactly as in ttyd's own window.
    """
    tmux = shutil.which("tmux") or "tmux"
    if TMUX_SOCKET:
        return [tmux, "-S", TMUX_SOCKET]
    return [tmux]


def terminal_tmux_check() -> dict:
    """Whether the panel and ttyd share one tmux server, for the self-test.

    ``socket`` is the server the panel opens windows on (run.sh hands the
    same one to ttyd), ``session`` the session ttyd shows and ``found``
    whether it is on that server. ``others`` lists any OTHER tmux server in
    the usual places holding a session of that name: the split this check
    exists for, where a window opened on one server is never seen on the
    other. Read only; never raises.
    """
    out = {"socket": TMUX_SOCKET, "session": TMUX_SESSION,
           "found": TMUX_SESSION in _tmux_sessions(), "others": []}
    tmux = shutil.which("tmux") or "tmux"
    mine = os.path.realpath(TMUX_SOCKET) if TMUX_SOCKET else ""
    for root in sorted({os.environ.get("TMUX_TMPDIR") or "/tmp", "/tmp"}):
        try:
            folders = [p for p in Path(root).glob("tmux-*") if p.is_dir()]
        except OSError:
            continue
        for folder in folders:
            try:
                sockets = [p for p in folder.iterdir() if p.is_socket()]
            except OSError:
                continue
            for sock in sockets:
                if os.path.realpath(sock) == mine:
                    continue
                try:
                    proc = subprocess.run(
                        [tmux, "-S", str(sock), "has-session", "-t",
                         f"={TMUX_SESSION}"],
                        capture_output=True, text=True, timeout=3)
                except (OSError, subprocess.SubprocessError):
                    continue
                if proc.returncode == 0:
                    out["others"].append(str(sock))
    out["ok"] = bool(TMUX_SOCKET) and out["found"] and not out["others"]
    return out


# ---------------------------------------------------------------------------
# The registry: many sessions, one attached
# ---------------------------------------------------------------------------

def _quietest(session: "ChatSession") -> tuple:
    """Which idle conversation to stop first: the least recently active one
    with nothing running in the background, which would die with it."""
    return (session.background > 0, session.last_activity)


class SessionRegistry:
    """Every conversation the panel is holding open, and which one is in front.

    The whole of the change this file's header describes lives here.
    ``ChatSession`` is unchanged in what it is — one process, one
    transcript, its own subscribers — and what is new is that there are
    several of them and that switching between them **stops nothing**. A
    session you switch away from mid-answer goes on answering: its events
    land in its own transcript and reach its own subscribers, and the rail
    shows it as still working.

    Three rules make that safe on a box that also runs a house.

    * **There is no cap unless a person sets one** (``chat_max_sessions``,
      default no limit). Every conversation may be live and busy at once;
      memory (``MEM_FLOOR_MB``) is what puts an IDLE one to sleep. A
      conversation with no process is free — it is a transcript and an id
      the CLI can resume.
    * **Eviction takes the least recently active IDLE session.** Never a
      busy one: the entire point of holding several is that an answer being
      written survives you looking somewhere else, and an LRU that could
      take the busy one would break exactly the thing it is here to
      protect. With every live session busy there is nothing to take, and
      that — not "Claude is still responding" — is the one 409 left.
    * **An evicted session keeps its transcript and says what happened.**
      Its entry stays here with the process gone, so switching back is
      instant and the notice explaining the gap is on screen; the next
      message starts the process again with ``--resume``, which is what
      the CLI's own store is for.
    """

    def __init__(self) -> None:
        self._sessions: list[ChatSession] = []
        self._attached: ChatSession | None = None
        # Serializes attach/open/new/close against each other: they all
        # spawn and stop processes, and two of them interleaving is the
        # `_swap_lock` bug one layer up.
        self._lock = asyncio.Lock()
        # How many processes the cap has stopped this run. A session that
        # was evicted and one that crashed look identical from outside.
        self._evicted = 0
        # Which conversations the cap has stopped and nobody has reopened
        # since: id -> when. The in-memory index for `row_state`; the same
        # fact rides in each transcript's `meta` so it survives a restart.
        self._evicted_ids: dict[str, float] = {}
        # Transcript meta read off disk for rows this registry is not
        # holding, keyed by id and guarded by the file's mtime: a listing is
        # thirty rows and a rail refresh is frequent, and re-parsing thirty
        # scrollbacks for a flag each time is the wrong price for it.
        self._meta_cache: dict[str, tuple[float, dict]] = {}
        # What a session spawned from here runs. Kept on the registry
        # rather than read from settings inside it, so this module still
        # never depends on the web layer — the server refreshes it on every
        # request, exactly as it refreshes the attached session's own.
        self.model = os.environ.get("BRAIN_MODEL", "")
        # The same, for "Let brAIn act without asking". False until the
        # server says otherwise, which is asking.
        self.skip_permissions = False
        # Called with a session whose reply has just landed, and with one
        # the CLI has just given an id; the server's.
        self.on_reply = None
        self.on_id = None
        _migrate_legacy()
        prune_transcripts()

    # -- membership ------------------------------------------------------

    def _adopt(self, session: ChatSession) -> ChatSession:
        # A conversation opened from the rail runs the model the chat is
        # set to, not whatever the environment said at boot.
        session.model = self.model
        session.skip_permissions = self.skip_permissions
        session._on_change = lambda _s: self._broadcast()
        session._on_id = self._named
        session._on_ask = self._announce_ask
        session._on_reply = lambda s: self.on_reply(s) if self.on_reply else None
        # The registry's conversations are the person's at the panel.
        session.reads_conversations = True
        self._sessions.append(session)
        self._trim_idle(keep=session)
        return session

    def _named(self, session: ChatSession) -> None:
        """The CLI has said which conversation this session is: a new chat
        has no id until its first message, and one that fell back gets
        another. The pointer a restart comes back to follows it."""
        if session is self._attached:
            _write_attached(session.session_id)
        if self.on_id is not None:
            self.on_id(session)

    def _trim_idle(self, keep: ChatSession) -> None:
        """Forget sessions we are no longer holding a process for.

        The cap above is on processes; this one is on bookkeeping. A
        forgotten session loses nothing that matters — its transcript is on
        disk and its conversation is Claude Code's — it just reopens by
        replay instead of instantly.

        Never ``keep``, the one just added: with enough live sessions it
        was the only one without a process, so every new chat was dropped as
        it opened. Nor one somebody's stream is on, whose next message would
        be answered by an object their page is not watching.
        """
        spare = [s for s in self._sessions
                 if not s.alive() and s.state != "starting"
                 and s is not self._attached and s is not keep
                 and not s._subs]
        for session in sorted(spare, key=lambda s: s.last_activity)[
                :max(0, len(spare) - MAX_TRACKED)]:
            self._sessions.remove(session)

    def get(self, session_id: str) -> ChatSession | None:
        """The session holding this conversation, if we hold it.

        Looked up by reading each session's own current id rather than
        through a key the registry maintains: an id changes underneath us
        (a fresh session announcing its own, a ``--resume`` the CLI
        refused), and a table of ids to keep in step with that is a second
        answer to "which conversation is this" waiting to go stale.
        """
        if not session_id:
            return None
        return next((s for s in self._sessions if s.session_id == session_id),
                    None)

    def by_key(self, key: str) -> ChatSession | None:
        """The held session with this viewer handle (``ChatSession.key``)."""
        if not key:
            return None
        return next((s for s in self._sessions if s.key == key), None)

    async def hold(self, session_id: str, replay: list[dict]) -> ChatSession:
        """Hold this conversation WITHOUT moving anybody's view to it.

        What a viewer's own send/stop/model/answer goes through when the
        conversation it names is not held (a restart, a trim): it is opened
        to be read — transcript, no process — and the send that follows
        starts the process through ``room_for`` like any other. Unlike
        ``open`` it never attaches, so another device's view is not moved.
        """
        if not session_id:
            raise ValueError("no conversation given")
        async with self._lock:
            existing = self.get(session_id)
            if existing is not None:
                return existing
            session = self._adopt(ChatSession())
            try:
                await session.resume(session_id, list(replay), spawn=False)
            except BaseException:
                if session in self._sessions:
                    self._sessions.remove(session)
                raise
            return session

    def attached(self) -> ChatSession:
        """The session the view is on, created on first use.

        Synchronous and never spawns: constructing a ``ChatSession`` reads
        a transcript and nothing else, which is what lets every existing
        caller keep asking for "the session" on the request path.
        """
        if self._attached is None:
            self._attached = self._adopt(ChatSession(_read_attached()))
        return self._attached

    def sessions(self) -> list[ChatSession]:
        return list(self._sessions)

    # -- what a row says about itself ------------------------------------

    def _find(self, session_id: str) -> ChatSession | None:
        """`get`, plus the session that TRIED to be this conversation.

        A --resume that fell back has a new id and a transcript showing
        the old one; the old row, if the CLI's store still lists it, is
        the conversation whose context is gone, and clicking it again
        would only fall back again. So it answers for that row too.
        """
        held = self.get(session_id)
        if held is not None or not session_id:
            return held
        return next((s for s in self._sessions
                     if s.meta.get("lost_from") == session_id), None)

    def _stored_meta(self, session_id: str) -> dict:
        """A transcript's `meta` for a conversation we are not holding —
        which after a restart is every conversation but the attached one."""
        path = transcript_path(session_id or "")
        if path is None:
            return {}
        try:
            mtime = path.stat().st_mtime
        except OSError:
            self._meta_cache.pop(session_id, None)
            return {}
        cached = self._meta_cache.get(session_id)
        if cached is not None and cached[0] == mtime:
            return cached[1]
        try:
            data = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            data = None
        meta = _clean_meta(data.get("meta")) if isinstance(data, dict) else {}
        self._meta_cache[session_id] = (mtime, meta)
        return meta

    def state_of(self, session: ChatSession | None, meta: dict | None = None,
                 *, view_only: bool = False) -> dict:
        """The one derivation, for a held session or for a bare `meta`.

        Order matters and is the argument. A record is a record whatever
        else is true. A live process answers before anything historical —
        except `context_lost`, which outranks "live" on purpose: the
        process is fresh and the transcript on screen is not its, and that
        is the one thing worth saying until the next message makes them
        agree. Off a process, an eviction is a paused row with a reason
        and everything else is simply paused. A session with no id and no
        process is the empty chat you are about to type into: "Ready".
        """
        if view_only:
            return row_state_payload("record")
        meta = session.meta if session is not None else (meta or {})
        alive = session is not None and session.alive()
        if meta.get("context_lost"):
            return row_state_payload("context_lost")
        if alive:
            if session.pending_permission:
                return row_state_payload("needs_ok")
            if session.state == "busy":
                return row_state_payload("answering")
            return row_state_payload("live")
        if meta.get("evicted_at"):
            return row_state_payload("paused_room")
        if session is not None and not session.session_id:
            return row_state_payload("live")
        return row_state_payload("paused")

    def row_state(self, session_id: str, view_only: bool = False) -> dict:
        """What one conversation row says: ``{state, label, hint}``."""
        if view_only:
            return self.state_of(None, view_only=True)
        session = self._find(session_id)
        if session is not None:
            return self.state_of(session)
        return self.state_of(None, self._stored_meta(session_id))

    def finding_of(self, session_id: str) -> int:
        """Which finding a conversation is about (0 for none), held or
        not — the listing's link back to the card it discusses."""
        session = self._find(session_id)
        if session is not None:
            return int(session.finding_ts or 0)
        return int(self._stored_meta(session_id).get("finding_ts") or 0)

    def composer_state(self) -> dict:
        """The attached conversation's state — what the composer renders."""
        return self.state_of(self.attached())

    # -- what the panel is told ------------------------------------------

    def live(self) -> list[dict]:
        """One row per conversation we are holding, for the rail's marks.

        Only sessions the CLI has named: a session with no id yet is the
        one you are typing into and has nothing to join onto a listing of
        conversations that exist.
        """
        rows = []
        for session in self._sessions:
            if not session.session_id:
                continue
            rows.append({
                "session_id": session.session_id,
                "state": session.state,
                "live": session.alive(),
                "busy": session.alive() and session.state == "busy",
                "needs_ok": bool(session.pending_permission),
                "attached": session is self._attached,
                "title": session.title(),
                "busy_since": session._busy_since,
                "last_activity": session.last_activity,
                # The pill and the sentence, derived once, here — the
                # three flags above stay for anything still reading them.
                "row_state": self.state_of(session),
            })
        return rows

    def summary(self) -> dict:
        """Counts for /api/diagnostics — a session stopped by the cap has
        to be tellable from one that crashed."""
        rows = self.live()
        return {
            "live": sum(1 for r in rows if r["live"]),
            "busy": sum(1 for r in rows if r["busy"]),
            "needs_ok": sum(1 for r in rows if r["needs_ok"]),
            "held": len(self._sessions),
            "max": max_sessions(),
            "evicted": self._evicted,
        }

    def _broadcast(self) -> None:
        """Push the listing to whoever is looking, live-only.

        The alternative is the rail polling, which would ask a question
        whose answer only changes when something else already had an event
        to send.
        """
        rows = None
        for session in self._watched():
            if rows is None:
                rows = self.live()
            session._emit({"type": "sessions", "sessions": rows}, keep=False)

    def _watched(self) -> list[ChatSession]:
        """Every held session somebody's stream is on — the attached one,
        and any a viewer opened by its own key. Each device has its own
        view now, so the listing goes to each of them."""
        out = [s for s in self._sessions if s._subs]
        if self._attached is not None and self._attached not in out:
            out.append(self._attached)
        return out

    def _announce_ask(self, session: ChatSession) -> None:
        """A background session is waiting on a person.

        The rail's badge is one half of this and it is not enough on its
        own: the card times itself out after ``PERMISSION_TIMEOUT``, and a
        question that declined itself while nobody was told is the silent
        failure the approval card exists to prevent.
        """
        pending = session.pending_permission or {}
        for viewer in self._watched():
            if viewer is session:
                continue
            viewer._emit({
                "type": "session_asks",
                "session_id": session.session_id or "",
                "title": session.title(),
                "tool": pending.get("tool") or "",
            }, keep=False)

    # -- switching -------------------------------------------------------

    def _attach_locked(self, session: ChatSession) -> None:
        old = self._attached
        self._attached = session
        _write_attached(session.session_id)
        if old is not None and old is not session:
            # On the OLD stream, because that is the one a viewer is
            # holding: the panel reconnects and its first frame is the new
            # session's snapshot, which is the contract the stream has had
            # since it was written.
            old._emit({"type": "switched",
                       "session_id": session.session_id or "",
                       "key": session.key}, keep=False)
        self._broadcast()

    async def attach(self, session_id: str) -> dict:
        """Put the view on a conversation we are already holding."""
        async with self._lock:
            session = self.get(session_id)
            if session is None:
                raise ValueError("that conversation is not open")
            self._attach_locked(session)
            return {"ok": True, "session_id": session.session_id,
                    "attached": True, "spawned": False}

    def _idle_others(self, target: ChatSession) -> tuple[list, list]:
        others = [s for s in self._sessions if s.alive() and s is not target]
        return others, [s for s in others if s.state != "busy"]

    async def _evict(self, victim: ChatSession, text: str) -> None:
        await victim.stop()
        self._evicted += 1
        # On the row as well as in the transcript: the notice below is
        # read only once somebody opens it, and "Paused to make room"
        # is what tells them, from the list, that opening it is what
        # picks it back up.
        now = time.time()
        victim.meta["evicted_at"] = now
        if victim.session_id:
            self._evicted_ids[victim.session_id] = now
        victim._emit({"type": "notice", "text": text})
        victim._persist()

    async def _close_idle_window(self, windows: list[dict],
                                 why: str) -> bool:
        """Close the quietest IDLE brAIn terminal window, if there is one.

        Idle is "nothing in or out for ``TERMINAL_IDLE_S``": tmux cannot see
        whether Claude is mid-thought, so a window that printed anything
        recently is treated as busy and left alone. Only windows brAIn
        opened are ever candidates. The conversation stays Claude Code's,
        and the list reopens it.
        """
        idle = [w for w in windows
                if w.get("own") and w["idle_s"] >= TERMINAL_IDLE_S]
        if not idle:
            return False
        victim = max(idle, key=lambda w: w["idle_s"])
        closed = await asyncio.to_thread(close_terminal_window,
                                         victim["window_id"])
        if closed:
            self._evicted += 1
            log.info("chat: closed an idle terminal window (%s, %s) for %s",
                     victim["window_id"], victim["session_id"] or "new",
                     why)
        return closed

    async def _make_room(self, target: ChatSession) -> None:
        """Make way for ``target``'s process.

        Two rules, and only the first can refuse. A cap the PERSON set
        (``chat_max_sessions``; none by default) is kept the way it always
        was — the quietest idle one is stopped, and with every live one
        busy that is the one 409. Then memory: below ``MEM_FLOOR_MB`` the
        least recently active idle processes are put to sleep until the box
        is back above it. A busy one is never touched, and with nothing
        idle the new one starts anyway — refusing a conversation because
        the others are all working is the limit the owner asked to lose.
        """
        cap = max_sessions()
        while cap is not None:
            others, idle = self._idle_others(target)
            # brAIn's terminal windows are Claude processes too, and count
            # against a person's cap like any chat.
            windows = [w for w in await asyncio.to_thread(terminal_windows)
                       if w["own"]] if len(others) < cap else []
            if len(others) + len(windows) < cap:
                break
            if not idle:
                if await self._close_idle_window(windows, f"the cap of {cap}"):
                    continue
                raise SessionCapReached(len(others) + len(windows), cap)
            await self._evict(
                min(idle, key=_quietest),
                "brAIn closed this chat's session to make room for "
                f"another one — it keeps {cap} alive at once "
                "(chat_max_sessions in Settings). Claude Code still "
                "has the conversation: your next message here picks "
                "it straight back up.")
        while True:
            free = mem_available_mb()
            if free is None or free >= MEM_FLOOR_MB:
                return
            others, idle = self._idle_others(target)
            if not idle and await self._close_idle_window(
                    await asyncio.to_thread(terminal_windows),
                    f"memory ({free} MB available, floor {MEM_FLOOR_MB} MB)"):
                continue
            if not idle:
                log.warning(
                    "chat: memory is short (%d MB available, floor %d MB) "
                    "and all %d open conversations are busy — starting "
                    "another anyway", free, MEM_FLOOR_MB, len(others))
                return
            victim = min(idle, key=_quietest)
            log.info("chat: memory is short (%d MB available, floor %d MB) "
                     "— putting the quietest idle conversation (%s) to sleep",
                     free, MEM_FLOOR_MB, victim.session_id or "unnamed")
            await self._evict(
                victim,
                "brAIn put this conversation to sleep while memory was "
                "short, to keep the house running. Claude Code still has "
                "it: your next message here picks it straight back up.")

    async def open(self, session_id: str, replay: list[dict],
                   spawn: bool = True) -> dict:
        """Attach to this conversation, opening a process for it if needed.

        Instant when we already hold it — no stop, no spawn, no replay,
        just a change of which session the stream serves.

        ``spawn=False`` is the rail's: a conversation opened to be read is
        attached with its transcript and no process, and the first message
        starts one (`room_for`, then `send`'s own start). A process per
        glance at an old chat was a Claude run nobody asked for.
        """
        if not session_id:
            raise ValueError("no conversation given")
        async with self._lock:
            existing = self.get(session_id)
            if existing is not None:
                spawned = False
                if not spawn and not existing.alive():
                    self._attach_locked(existing)
                    return {"ok": True, "session_id": existing.session_id,
                            "key": existing.key,
                            "resumed": None, "events": len(existing.events),
                            "attached": True, "spawned": False}
                await self._make_room(existing)
                # Reopened: whatever the cap did to it is over (start()
                # clears the transcript's copy once the process is up).
                self._evicted_ids.pop(session_id, None)
                if not existing.alive():
                    # Held but stopped — by the cap, or by a handoff. The
                    # transcript is already right, so this is a start, not
                    # a resume: replaying over it would wipe the notice
                    # that explains the gap. It spawns with what the chat
                    # is set to NOW, as `_adopt` does for a new one — or a
                    # switch flipped while it was stopped would spawn the
                    # old way and be respawned on the first message.
                    existing.model = self.model
                    existing.skip_permissions = self.skip_permissions
                    await existing.start()
                    spawned = True
                self._attach_locked(existing)
                return {"ok": True, "session_id": existing.session_id,
                        "key": existing.key,
                        "resumed": not existing.resume_fell_back,
                        "events": len(existing.events), "attached": True,
                        "spawned": spawned}
            session = self._adopt(ChatSession())
            try:
                if spawn:
                    await self._make_room(session)
                out = await session.resume(session_id, list(replay),
                                           spawn=spawn)
            except BaseException:
                # Never leave a half-opened session in the listing: it has
                # no process, no transcript worth keeping, and it would
                # count against nothing but somebody's understanding.
                if session in self._sessions:
                    self._sessions.remove(session)
                raise
            self._attach_locked(session)
            out["attached"] = True
            out["spawned"] = spawn
            out["key"] = session.key
            return out

    async def room_for(self, session: ChatSession) -> None:
        """Make room for a stopped session that is about to be spoken to.

        A conversation opened to be read has no process, and neither does
        one the cap paused; the next message starts one. Asked here first,
        so that start counts against the cap like every other spawn rather
        than slipping past it because it came in through `send`.
        """
        if session.alive():
            return
        async with self._lock:
            await self._make_room(session)
            self._evicted_ids.pop(session.session_id or "", None)

    async def new(self, finding_ts: int = 0,
                  current: ChatSession | None = None,
                  spawn: bool = True, attach: bool = True) -> dict:
        """Start a conversation, leaving whatever else is open alone.

        ``finding_ts`` is the Discuss route's: the new conversation is about
        that finding from its first spawn. It goes through here rather than
        through ``reset`` on the attached session because the attached one
        may be mid-answer, and Discuss used to kill that answer — and its
        approval card — to make room for a question about something else.
        """
        async with self._lock:
            # The asking viewer's own conversation when it named one: the
            # globally attached one may be another device's empty chat, and
            # reusing that would put two devices in one conversation.
            current = current if current in self._sessions else self._attached
            if current is not None and not getattr(current, "_claimed", False) \
                    and not current.events \
                    and current.state != "busy":
                # Nothing was ever said in the one on screen. Spending a
                # slot on a second empty chat is a process for nothing.
                if not spawn:
                    # Claimed for the prompt about to be sent into it: until
                    # that lands it still looks empty, and a second Ask in
                    # the same moment must not reuse it too.
                    current._claimed = True
                return await current.reset(finding_ts, spawn=spawn)
            session = self._adopt(ChatSession())
            session._claimed = not spawn
            session.about(finding_ts)
            if spawn:
                # ``spawn=False`` is the prompt-answering path (Ask, Discuss):
                # the request returns at once with the key, and the send that
                # follows in the background starts the process through
                # ``room_for`` — so no request waits out START_GRACE.
                try:
                    await self._make_room(session)
                    await session.start()
                except BaseException:
                    if session in self._sessions:
                        self._sessions.remove(session)
                    raise
            if attach:
                self._attach_locked(session)
            return {"ok": True, "session_id": session.session_id,
                    "key": session.key}

    async def close(self, session_id: str) -> bool:
        """Stop one conversation's process. The conversation is the CLI's.

        And **stop holding it**, whichever one it was. Deleting a
        conversation is refused while the registry holds it, and the
        refusal names this route as the way out — so a close that left the
        attached session in the listing answered that refusal with the
        same sentence a second time, which is the dead end the refusal
        exists to avoid. Closing the one on screen therefore detaches: the
        view lands on a fresh conversation that has not spawned anything,
        and the old stream is told to reconnect exactly as a switch tells
        it.
        """
        async with self._lock:
            session = self.get(session_id)
            if session is None:
                return False
            await session.stop()
            self._sessions.remove(session)
            if session is self._attached:
                self._attached = None
                _forget_attached()
                self.attached()          # a fresh, unspawned conversation
                session._emit({"type": "switched", "session_id": ""},
                              keep=False)
            self._broadcast()
            return True

    def end_streams(self) -> None:
        """Shutdown: every page's stream ends now, the way one that fell
        behind does (`_emit`), and the page connects again by itself. A
        stream never ends of its own accord, and the web server waits for
        every open answer before it lets the rest of the shutdown run."""
        for session in self._sessions:
            for q in list(session._subs):
                try:
                    q.put_nowait({"event": "__overflow__"})
                except asyncio.QueueFull:
                    # Nobody is reading it: the server's own limit ends it.
                    pass

    async def stop_all(self) -> None:
        """Shutdown: our children do not outlive us."""
        for session in list(self._sessions):
            busy = session.state == "busy"
            await session.stop()
            if busy:
                # Left as a power cut leaves it, so whatever opens this
                # conversation next says the answer was cut off (`_load`,
                # `resume`). A line written here went unseen: `resume`
                # draws the conversation from Claude Code's own record.
                session.meta["answering"] = True
                session._persist()


# One registry per add-on, created lazily so importing this module (which the
# tests do) never spawns anything.
_registry: SessionRegistry | None = None


def registry() -> SessionRegistry:
    global _registry
    if _registry is None:
        _registry = SessionRegistry()
    return _registry


def session() -> ChatSession:
    """The attached session — what every caller that only knows about one
    conversation is asking for."""
    return registry().attached()
