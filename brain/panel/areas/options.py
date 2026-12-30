"""The add-on's effective options: one value for each setting, wherever it was edited."""
from __future__ import annotations

import fcntl
import logging
import os
import time
from pathlib import Path

from aiohttp.abc import AbstractAccessLogger

import addon_options
import engine
import fixer
import minecraft_companion
import permission_mode
import settings_store

log = logging.getLogger("brain")

HERE = Path(__file__).resolve().parent.parent
INSIGHTS_DIR = Path(os.environ.get("BRAIN_DIR", "/data/insights"))
ADDON_VERSION = os.environ.get("ADDON_VERSION", "dev")
REFRESH_HOURS = float(os.environ.get("BRAIN_REFRESH_HOURS", "24") or 0)
HISTORY_DAYS = int(os.environ.get("BRAIN_HISTORY_DAYS", "7") or 7)
# Dated per-run copies of each category insight (0 for either disables history)
HISTORY_KEEP_RUNS = int(os.environ.get("BRAIN_HISTORY_KEEP_RUNS", "40") or 40)
HISTORY_KEEP_DAYS = int(os.environ.get("BRAIN_HISTORY_KEEP_DAYS", "30") or 30)


def insights_enabled() -> bool:
    """The `enable_insights` option, as run.sh exports it.

    Read at call time the way `terminal_proxy._enabled` reads its twin,
    so a test can drive the scheduler either way without reloading the
    module. run.sh exported this for two releases and nothing read it:
    the option switched off a face in the docs and nowhere else.
    """
    return os.environ.get("BRAIN_ENABLE_INSIGHTS", "true").lower() != "false"
# Candidate facts wait here for the consolidator. Same directory the
# terminal, voice reflection, and study sessions write to — one queue.
MEMORY_INBOX_DIR = Path(os.environ.get(
    "BRAIN_MEMORY_INBOX", "/config/.brain/memory/inbox"))
# The home's consolidated memory document — the same file `brain memory`
# reads in the terminal and the consolidator owns. Viewable and editable
# from the Memory tab; the panel queues changes rather than writing here
# directly, so the consolidator stays the single writer.
SHARED_MEMORY_FILE = Path(os.environ.get(
    "BRAIN_MEMORY_FILE", "/config/.brain/memory/memory.md"))
MAX_MEMORY_CHARS = 100_000
# How much of the filing queue the Memory tab is sent, and how long one
# queued fact may be on screen. The list is capped and the COUNT is not:
# a truncated list that also truncated its own count would be the same
# disagreement this list was rebuilt to end, in a subtler place.
INBOX_LIST_MAX = 100
MAX_INBOX_TEXT = 500
# Touched by the consolidator at the end of every successful pass (including
# a pass that found the inbox already empty). Its mtime says when memory.md
# last moved — which is what tells a stale error apart from a live one. It
# used to carry more than that: the Memory tab derived its "still waiting"
# list by keeping ledger facts newer than this mtime, which is a guess at
# the queue rather than the queue. It reads the inbox now.
MEMORY_MARKER_FILE = Path(os.environ.get(
    "BRAIN_MEMORY_MARKER", "/config/.brain/memory/.last_consolidated"))

# Same skeleton `brain memory` starts from, so the CLI and the panel
# agree on the document's shape.
MEMORY_TEMPLATE = """# Home Memory

<!-- This file is user-editable — add, correct, or delete anything. -->

## Preferences

## Entity nicknames

## Household patterns

## Device notes
"""

# Whether the consolidator has pending work, surfaced to the panel so the
# Memory tab can say "queued" rather than pretending an edit landed
# instantly. The merge itself happens in the consolidator, not here.
MEMORY_STATE: dict = {"merging": False, "error": "", "filed": 0, "done_at": 0}
# Used to age a queue that has never been consolidated: on a fresh
# install "no marker" means "not yet", not "wedged".
_process_start = time.time()

# The consolidator's lock, which is also the only honest answer to "is a
# pass running right now". MEMORY_STATE only knows about passes this panel
# started; the daemon's own — daily, or early once the inbox passes 20 facts
# — used to happen entirely in silence, so the Memory tab could sit there
# showing a queue that was in fact being emptied as you watched.
MEMORY_DIR = Path(os.environ.get("BRAIN_MEMORY_DIR", "/config/.brain/memory"))
CONSOLIDATE_LOCK = MEMORY_DIR / ".consolidate.lock"
# The consolidator stamps this when a pass starts and removes it when the pass
# ends. Read only while the lock is held, so one left behind by a killed pass
# is never shown as a pass in flight.
CONSOLIDATE_RUNNING_MARKER = MEMORY_DIR / ".consolidating"


def _consolidation_running() -> bool:
    """True while any consolidator holds the lock.

    A *shared* lock is enough to ask the question and is the important
    detail: taking an exclusive one, even for a moment, would make this
    read-only status check something a real pass could block on.
    """
    try:
        fd = os.open(CONSOLIDATE_LOCK, os.O_RDONLY)
    except OSError:
        return False          # no lock file yet: nothing has ever run
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    except OSError:
        return True           # somebody holds it exclusively
    finally:
        os.close(fd)


def _consolidation_running_for() -> int:
    """How long the pass now running has been going (seconds, 0 = unknown).

    So the tab can count up instead of promising a duration. "This takes a
    few minutes" was the honest shape of the answer and still left you unable
    to tell a slow pass from a stuck one, which is the only thing you
    actually want to know while watching it.

    Elapsed rather than a start timestamp: the marker's mtime is on the
    add-on's clock and the tab renders on the browser's, and an ingress panel
    is often open on a phone whose clock is minutes off. Subtracting here
    means the two clocks never have to agree.
    """
    try:
        started = CONSOLIDATE_RUNNING_MARKER.stat().st_mtime
    except OSError:
        return 0
    return max(0, int(time.time() - started))


MODEL = os.environ.get("BRAIN_MODEL", "").strip()
TIMEOUT_S = int(float(os.environ.get("BRAIN_TIMEOUT_MIN", "8") or 8) * 60)

# The memory consolidator, run on demand from the Memory tab's "File into
# memory now". Normally a daemon on its own cadence (daily, or early once the
# inbox passes 20 pending facts) — this is the same pass, triggered by hand.
CONSOLIDATE_SCRIPT = os.environ.get(
    "BRAIN_CONSOLIDATE_SCRIPT", "/opt/scripts/brain-memory-consolidate.sh")
# Longer than anything the pass can legitimately spend: its own Claude call
# (480s by default) plus the wait for a lock the daemon may be holding. A
# ceiling below that turned a slow pass into a killed one — and the request
# carrying it into a five-minute POST that ended in a 502.
CONSOLIDATE_TIMEOUT_S = int(os.environ.get("BRAIN_CONSOLIDATE_TIMEOUT", "1200"))
# The consolidator's "someone else holds the lock" exit code. It is not a
# failure of the pass, but it is not a filing either — reporting it as
# success is what made the button claim it had filed facts it hadn't.
CONSOLIDATE_BUSY_RC = 75

# One "Fix it" run. Wall-clock is the real guard, not turns: an agentic run
# that gets truncated mid-edit leaves the house half-changed.
FIX_MAX_TURNS = int(os.environ.get("BRAIN_FIX_MAX_TURNS", str(fixer.DEFAULT_MAX_TURNS)))
FIX_TIMEOUT_S = int(os.environ.get("BRAIN_FIX_TIMEOUT", "900"))
FIX_JOB_PREFIX = "fix-"

# The read-only look that now happens first. Cheaper than the fix in both
# budgets because it reads the house and writes a paragraph, where the fix
# has to make the change and then prove it took — and a person is waiting
# in front of this one, which the fix cannot say.
PLAN_MAX_TURNS = int(os.environ.get("BRAIN_PLAN_MAX_TURNS",
                                    str(fixer.DEFAULT_PLAN_MAX_TURNS)))
PLAN_TIMEOUT_S = int(os.environ.get("BRAIN_PLAN_TIMEOUT", "300"))
PLAN_JOB_PREFIX = "plan-"

# ---------------------------------------------------------------------------
# Effective options
# ---------------------------------------------------------------------------
# ONE value per option, wherever you edit it. The add-on's own options (the
# Configuration tab) are the source of truth: the panel reads them live from
# the Supervisor and writes back to them, so a change in the ⚙ dialog shows
# up on the Configuration tab and vice versa — no restart, no drift.
#
# Precedence, highest first:
#   1. a local override in settings_store — which now only exists when the
#      panel could NOT reach the Supervisor, since a successful write clears
#      it. It wins so a save always takes effect; the next startup promotes
#      it into the add-on's options (see _options_sync)
#   2. the add-on's options, read live from the Supervisor (the normal case)
#   3. the env-derived constants above, captured from the options at startup


def _opt(name: str, fallback):
    val = settings_store.load().get(name)
    if val is None:
        val = addon_options.get(name)
    return fallback if val is None else val


def eff_refresh_hours() -> float:
    return float(_opt("refresh_hours", REFRESH_HOURS))


def eff_history_days() -> int:
    return int(_opt("history_days", HISTORY_DAYS))


def eff_keep_runs() -> int:
    return int(_opt("history_keep_runs", HISTORY_KEEP_RUNS))


def eff_keep_days() -> int:
    return int(_opt("history_keep_days", HISTORY_KEEP_DAYS))


def eff_model() -> str:
    return str(_opt("model", MODEL))


def eff_skip_permissions() -> bool:
    """"Let brAIn act without asking", as the terminal and the chat read it.

    Only an explicit True means act. The precedence is the mirrored
    options' — a local override, the add-on's live options, the value
    run.sh exported at startup — with one turn that is about which stale
    value is safe. A local override exists only because a write to the
    Supervisor failed, and it outlives whatever is done on the
    Configuration tab afterwards. A stale "ask" costs a prompt; a stale
    "act" goes on acting after somebody turned the switch off there. So a
    local False still wins, and a local True counts only where there is
    no live Supervisor value to outrank it. YOLO mode is on top of all of
    it: with YOLO on, brAIn acts without asking whatever the switch says.
    """
    if yolo_mode():
        return True
    local = settings_store.load().get(permission_mode.OPTION)
    if local is False:
        return False
    live = addon_options.get(permission_mode.OPTION)
    if isinstance(live, bool):
        return live
    if local is True:
        return True
    return permission_mode.startup()


# YOLO mode: the opt-in that removes every restriction brAIn has. The
# panel's own setting is the authority; the file is how the processes that
# cannot import the panel (the MCP server, the PreToolUse hooks, both
# running as the claude user) hear it. Spelled the same in every reader, and
# in /data, which that user can only read: under /config any session that can
# write a file could switch its own restrictions off.
YOLO_FILE = Path(os.environ.get("BRAIN_YOLO_FILE", "/data/brain-yolo"))
YOLO_FILE_WAS = Path("/config/.brain/yolo")
# What `common.person_only` tells a command from inside the add-on: the page is
# where a person is signed in, and these are that person's to change.
PERSON_ONLY = ("Only a person can change that, in the brAIn panel in Home "
               "Assistant")
RULES_PERSON_ONLY = ("Only a person can change the house rules, in the brAIn "
                     "panel in Home Assistant")


def yolo_mode() -> bool:
    """Whether YOLO mode is on. Only an explicit True from the settings
    store is on: an unreadable file is off, the direction that keeps the
    restrictions."""
    try:
        return settings_store.load().get("yolo_mode") is True
    except Exception:  # noqa: BLE001 — an unreadable store is off
        return False


def person_acts() -> bool:
    """Whether a run a PERSON asked for, from any surface, may act.

    "Let brAIn act without asking" was a switch for the terminal and the
    chat, and every other place a person types to brAIn — a reply under a
    notification, a reply under a card in Morph, a task Morph or Design
    with brAIn hands over — answered read-only whatever it said. So the
    same words got "done" in the chat and "I can't change anything here"
    one screen over. This is the one answer every such surface asks: the
    switch, exactly as the chat reads it. Unattended runs (cards, the
    Resident, the brief) never ask it and stay read-only.
    """
    return eff_skip_permissions() is True


# A change takes longer than an answer: a reply that edits an automation,
# checks it and reloads is several minutes, not one.
PERSON_ACT_TIMEOUT_S = 600

# The sentence an acting reply is told in place of "you can change nothing".
PERSON_ACT_TOOLS = (
    "You have the same reach as the brAIn chat: every Home Assistant tool, "
    "shell commands and file edits under /config. Read before you answer. "
    "If they ask you to change something, make the change, check it, and "
    "say in one sentence what changed. Protected entities and house rules "
    "still hold; if one refuses, say so.")


def _publish_minecraft_house() -> None:
    """The same switch for brAIn's Minecraft companion, whose capability
    paragraph says whether a trusted grown-up's house change acts at once
    or waits for approval (#675). A game setting never fails a publish."""
    try:
        minecraft_companion.publish_house(eff_skip_permissions(), yolo_mode())
    except Exception:  # noqa: BLE001
        log.debug("could not publish the switch for brAIn in Minecraft", exc_info=True)


def _answer(result: dict) -> dict | None:
    """The object a run answered with: the CLI's validated one first.

    A run that carried a `--json-schema` comes back with `data` — the
    object the CLI checked against the schema before it was sent — and
    that wins over anything parsed out of the text, because a reply the
    CLI validated cannot be a fenced block with a comma missing. A run
    on a CLI too old for the flag has no `data`, and the text is what it
    always was.
    """
    data = result.get("data")
    if isinstance(data, dict):
        return data
    return engine.extract_json(result.get("text") or result.get("raw") or "")


def eff_chat_model() -> str:
    """The chat terminal's model: its own choice, else the global one.

    A panel setting rather than an add-on option, because it is chosen from
    inside the chat for the chat — the insight runs and the listeners keep
    following the Configuration tab.
    """
    return str(settings_store.load().get("chat_model") or "") or eff_model()


def eff_gather_mode() -> str:
    return settings_store.load().get("gather_mode", "search")




def eff_timeout_s() -> int:
    return int(_opt("timeout_minutes", TIMEOUT_S / 60) * 60)


def startup_options() -> dict:
    """The option values this process started with (from the environment).

    Also what an emptied ⚙ field reverts to.
    """
    return {
        "refresh_hours": int(REFRESH_HOURS),
        "history_days": HISTORY_DAYS,
        "history_keep_runs": HISTORY_KEEP_RUNS,
        "history_keep_days": HISTORY_KEEP_DAYS,
        "model": MODEL,
        "timeout_minutes": TIMEOUT_S // 60,
        "dangerously_skip_permissions": permission_mode.startup(),
    }


def addon_defaults() -> dict:
    """The add-on's Configuration-tab values, live from the Supervisor.

    Falls back to the startup values when the Supervisor can't be reached.
    """
    startup = startup_options()
    opts = addon_options.snapshot()
    if opts is None:
        return startup
    live = {}
    for name, value in startup.items():
        current = opts.get(addon_options.OPTION_KEYS[name])
        live[name] = value if current is None else current
    return live


def effective_options() -> dict:
    """What generation actually uses right now — never None, never blank.

    This is what the ⚙ dialog renders in its fields: with add-on options in
    play every field has a real value, so nothing shows as an empty box
    whose meaning you have to guess.
    """
    return {
        "refresh_hours": int(eff_refresh_hours()),
        "history_days": eff_history_days(),
        "history_keep_runs": eff_keep_runs(),
        "history_keep_days": eff_keep_days(),
        "model": eff_model(),
        "timeout_minutes": eff_timeout_s() // 60,
        "dangerously_skip_permissions": eff_skip_permissions(),
    }


BIND_HOST = "0.0.0.0"
BIND_PORT = 8099
# Per-install secret embedded in /local card-mirror file names.
CARD_TOKEN_FILE = Path(
    os.environ.get("BRAIN_SECRETS", "/data/secrets")) / "card_token"
MAX_HTML_BYTES = 400_000
# How many entities one card may keep live. A visualization that wants a
# dozen is a dashboard, which the contract already forbids; the cap is
# here as well because the contract is advice and this is the thing that
# decides what the panel will fetch on a timer.
MAX_LIVE_ENTITIES = 12
# How often a card on screen asks for them. Slower than the house changes
# and far slower than a person can read: this is a card being current, not
# a live feed, and every visible card pays for it on every tick.
LIVE_POLL_S = 15
MAX_CUSTOM_KEPT = 12
# Characters per token, for the ONE number that has to exist before the run
# does: what a prompt is about to cost. Approximate by nature — the real
# count comes back in the result envelope and is what everything downstream
# reports — so anywhere this is shown it is prefixed with "~".
CHARS_PER_TOKEN = 4
# The runaway guard on a searching run — not a budget. The timeout is what
# bounds a card; this only ends a run that has stopped converging, and a run
# that trips it is landed (engine._run_cli) rather than thrown away, so the
# number is large and nobody is asked about it.
ANALYST_MAX_TURNS = 40

logging.basicConfig(
    level=getattr(logging, os.environ.get("BRAIN_LOG_LEVEL", "info").upper(), logging.INFO),
    format="[insights] %(levelname)s %(message)s",
)


def log_safe(text) -> str:
    """A string off the wire, safe to put in a log line.

    A sentence somebody typed reaches the log in three places now — the
    room a scene set is for, the one-off's own title — and a log line is
    read by a person scanning for what went wrong. A newline in it writes
    a second line that looks like brAIn's own, which is how a log stops
    being evidence; the two `replace` calls are literal because that is
    the barrier a scanner can follow, and the printable filter takes the
    control characters a terminal would act on. Capped, because a log
    line is a sentence rather than a payload.
    """
    flat = str(text or "").replace("\r", " ").replace("\n", " ")
    return "".join(ch for ch in flat if ch.isprintable())[:60]


class QuietAccessLogger(AbstractAccessLogger):
    """The add-on log is where you look when something is wrong.

    An open panel polls: status every 20s, the knowledge payload while a
    consolidation runs, findings, the chat stream. Logging a line for each
    put a request every two seconds into the add-on log — thousands of
    identical 200s that pushed the one line explaining a failure off the
    top of the page. Nobody has ever debugged brAIn from its access log,
    and everybody has had to scroll past it.

    So: nothing is logged for a routine poll that succeeded. Anything that
    failed is logged, at warning, because that is the shape of the thing
    you came looking for. ``log_level: debug`` in the add-on options gets
    every request back, with its timing — one switch for "tell me
    everything", rather than an option of its own for each thing that is
    noisy.
    """

    # Endpoints the panel asks for on a timer. Everything else — a POST, a
    # delete, a page load — is a thing somebody did, and gets a line.
    POLLED = ("/api/status", "/api/knowledge", "/api/memory/state",
              "/api/insights", "/api/findings", "/api/onboarding",
              "/api/auth/setup/status", "/api/chat/",
              "/api/upgrades/state")

    def log(self, request, response, time):
        status = response.status
        if status >= 400:
            self.logger.warning('%s %s -> %s', request.method, request.path, status)
            return
        if VERBOSE_ACCESS_LOG:
            self.logger.info('%s %s -> %s (%.3fs)',
                             request.method, request.path, status, time)
            return
        if request.method == "GET" and request.path.startswith(self.POLLED):
            return
        self.logger.info('%s %s -> %s', request.method, request.path, status)


VERBOSE_ACCESS_LOG = os.environ.get("BRAIN_ACCESS_LOG", "").lower() in (
    "1", "true", "yes", "on")
