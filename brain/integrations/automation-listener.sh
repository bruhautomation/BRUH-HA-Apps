#!/usr/bin/with-contenv bashio

# Automation Integration Listener
# Allows Home Assistant automations to trigger Claude Code tasks
#
# Communication with the HA custom integration uses a shared file directory:
#   /config/.brain/tasks/        - incoming task requests (JSON)
#   /config/.brain/task_results/ - outgoing task results (JSON)
#
# Request format:  {"id": "<uuid>", "prompt": "...", "notify": true,
#                   "notify_entity": "notify.mobile_app", "ts": <epoch>,
#                   "timeout": <secs>}  (+ optional model, tools, schema,
#                   memory, scheduled, lean, person_words, and kind
#                   "conversation" with an optional session_id; a game
#                   task — tools minecraft or minecraft_trusted — may name
#                   a session_id too, and so may a Morph task with
#                   "thread": true)
# Response format: {"id": "<uuid>", "result": "claude output",
#                   "status": "completed" | "failed", "error": "<code>"}
#                   (+ "session_id" and "resumed" on a conversation, a
#                   game task and a Morph thread)
#
# A Morph thread (`source` morph, `"thread": true`: a card's variants round)
# resumes its own session and answers with the session it ended in, so the
# next round on the same card carries on the same thread. Nothing else
# about the task changes: its tools are the ones it asked for, it is not a
# conversation, and it is claimed under Morph like any Morph task.
#
# A `conversation` task (Morph's Ask, brAIn 3.0) runs as brAIn's chat
# would: channel `chat`, so the action gate asks (which a headless run
# refuses with a sentence) or, with "Let brAIn act without asking" on,
# allows; `--resume <session_id>` when the task names one, falling back to a
# fresh session — said in the result — when the CLI no longer holds it; and
# its session is NOT claimed in the run-source ledger, so it is the
# person's own conversation in brAIn's Chats rail and can be picked up there.
#
# A game task (brAIn's Minecraft faculty: tools `minecraft` or
# `minecraft_trusted`) resumes the player's session the same way and says
# which session it ended in — on the game's OWN channel, never the chat's,
# because the MCP server and the action gate hold that channel to the game.
# A lost session starts fresh with nothing said in the reply: the player
# reads it in a game's chat, where a sentence about sessions is noise.
#
# `status` is the half of the result that says whether `result` is an
# ANSWER. Until it could say "failed", every task was "completed" — an
# expired login, a timeout and a run that produced nothing included — and
# the sentence about the failure was handed back as if Claude had said it.
# `error` is a closed word beside a failure (refused, paused, budget, auth,
# timeout, permission, max_turns, empty, error, safeguard, stopped, and
# interrupted when brAIn itself was stopped), and the text is still the
# sentence a person reads; BRight's director already raised on any status
# but "completed", and the integration's bridge raises on it now too.
#
# The integration sends the window it will wait ("timeout") with each task;
# the listener keeps the claude process comfortably inside that window so a
# result is always written before the bridge stops polling.
#
# Permissions:
#   This listener does NOT use --dangerously-skip-permissions. Instead, tool
#   permissions are granted via /config/.claude/settings.local.json, which
#   pre-approves all MCP, Bash, Read, Write, and Edit tools. This avoids the
#   root-user restrictions of the flag while still allowing non-interactive use.

set -e

# Source the Claude environment written by run.sh — FIRST, before anything
# below copies a BRAIN_* option into a local name. The `with-contenv` shebang
# reloads the s6 container environment and drops the exports run.sh made, so
# this file is the only route an add-on option has into a listener.
#
# Order is load-bearing. A `${BRAIN_x:-default}` that runs before the source
# freezes the fallback: the value arrives afterwards under its own name, but
# the local alias already holds the default and nothing reads it again. That
# is not a variable that is missing, it is a variable that is late — which is
# why it went unnoticed for so long. `automation_max_turns` was pinned to 10
# for everyone, whatever the option said, and the only visible trace was the
# `MaxTurns:` line in the task log.
if [ -r /data/.brain_env ]; then
    # shellcheck disable=SC1091
    source /data/.brain_env
fi

# Which door a Claude run came through, for the MCP server every task
# launches (it inherits this environment): a task is not a voice turn and
# not a person at the terminal, and the server's per-channel rules key on
# the word. Exported here, once, so every invocation below carries it —
# the run, its landing and its post-cleanup retry are one task.
export BRAIN_CHANNEL=task
# A task is never the person at the panel, even one widened to the chat's
# channel: it may not read the household's past conversations.
unset BRAIN_CONVERSATIONS BRAIN_CONVERSATIONS_KEY

SUPERVISOR_TOKEN="${SUPERVISOR_TOKEN:-}"
SHARED_DIR="/config/.brain"
TASKS_DIR="$SHARED_DIR/tasks"
RESULTS_DIR="$SHARED_DIR/task_results"
LOG_DIR="$SHARED_DIR/logs"

# The day's debug log for `kind`, by path. Created owner-only (it holds full
# transcripts) and owned by the claude user, who reads it back from a
# session; this listener runs as root, and a root-owned 0600 file is one the
# session cannot open (#642). Root can still append to a claude-owned file.
today_log() {
    local file="$LOG_DIR/$1-$(date +%Y%m%d).log"
    if [ ! -e "$file" ]; then
        ( umask 077; : >> "$file" ) 2>/dev/null || true
        if [ "$(id -u)" = "0" ]; then
            chown claude:claude "$file" 2>/dev/null || true
        fi
    fi
    printf '%s' "$file"
}
# One line per tool call a task makes (scripts/brain-task-progress.sh, a hook
# in headless_settings.json), read by whoever handed the task over.
PROGRESS_DIR="$SHARED_DIR/task_progress"
# Pictures a task hands in (BRUH Bambu Studio's print failure check): read
# once, given to the run as image blocks, and deleted. Only this folder.
TASK_IMAGE_DIR="${BRAIN_TASK_IMAGE_DIR:-$SHARED_DIR/task_images}"

# The runaway guard on one task — not a budget, and not an add-on option:
# the task's own timeout is what bounds it, and a multi-step config edit
# truncated mid-way leaves the house half-changed, which is worse than a
# slow one. BRAIN_AUTOMATION_MAX_TURNS is an override for somebody who sets
# it by hand. A run that trips it is landed (brain-landing.sh) rather than
# reported as a failure.
MAX_TURNS="${BRAIN_AUTOMATION_MAX_TURNS:-200}"

# Default process-level timeout for claude -p commands (seconds), used when a
# task doesn't carry its own timeout. The integration's task default (300s)
# matches this; per-task timeouts in the payload always take precedence.
CLAUDE_TIMEOUT="${BRAIN_AUTOMATION_TIMEOUT:-300}"

# Subtracted from a task's bridge timeout to get the claude process limit,
# leaving room to write the result file before the bridge gives up.
TIMEOUT_MARGIN=15

mkdir -p "$TASKS_DIR" "$RESULTS_DIR" "$LOG_DIR"

# Lets a task's transcript be labelled "Automation" in the Chats rail
# instead of sitting there looking like something you typed. Optional: an
# image without it just leaves tasks unlabelled.
if [ -r /opt/scripts/brain-run-source.sh ]; then
    # shellcheck disable=SC1091
    source /opt/scripts/brain-run-source.sh
fi
# A task that ends on the turn cap is landed on its own session rather than
# answered with an error (see the library for why). Optional, like the
# ledger above: without it a tripped cap is what it was before.
if [ -r /opt/scripts/brain-landing.sh ]; then
    # shellcheck disable=SC1091
    source /opt/scripts/brain-landing.sh
fi
# Which MCP servers a task may load: brAIn's own, and none of the account's
# connectors (see the library for why).
if [ -r /opt/scripts/brain-mcp-scope.sh ]; then
    # shellcheck disable=SC1091
    source /opt/scripts/brain-mcp-scope.sh
fi
# "Let brAIn act without asking" (brain_perms_flag): whether a task a person
# asked for runs with the chat's reach. Optional: without the library no task
# is widened, which is the direction a missing guard may fall.
if [ -r /opt/scripts/brain-permissions.sh ]; then
    # shellcheck disable=SC1091
    source /opt/scripts/brain-permissions.sh
fi

# A task a PERSON asked for — a conversation (Morph's Ask, Design with brAIn)
# or one carrying their words (Morph's Tell) — is the chat by another door.
# With "Let brAIn act without asking" on it gets exactly what the chat gets:
# the full grant whatever scope the caller asked for, the chat's channel (so
# the action gate's switch path applies), and no permission prompts. Off,
# nothing changes. A task nobody typed (an insight job, BRight's director,
# an automation's brain.run_task) is never widened by this.
#   person_task_acts "<conversation>" "<words>"  → exit 0 to widen
person_task_acts() {
    local conversation="$1" words="$2"
    [ "$conversation" = "true" ] || [ -n "$words" ] || return 1
    command -v brain_perms_flag > /dev/null 2>&1 || return 1
    [ -n "$(brain_perms_flag)" ]
}

# Resolve the claude binary (see assist-listener.sh for details).
CLAUDE_BIN="claude-run"
if [ ! -x /usr/local/bin/claude-run ]; then
    if [ "$(id -u)" = "0" ] && command -v su-exec >/dev/null 2>&1; then
        CLAUDE_BIN="su-exec claude /root/.local/bin/claude"
    fi
fi
# The library asks the CLI what it supports; asked here once, the answer is
# every task's (each runs in a subshell of this one).
if command -v brain_mcp_scope > /dev/null 2>&1; then
    # shellcheck disable=SC2086
    brain_mcp_scope ${CLAUDE_BIN}
fi

bashio::log.info "Automation listener starting (UID=$(id -u), claude=$CLAUDE_BIN, max_turns=$MAX_TURNS, default_timeout=${CLAUDE_TIMEOUT}s)..."
bashio::log.info "Watching $TASKS_DIR for automation tasks"
bashio::log.info "Debug logs: $LOG_DIR/automation-*.log"

# ---------------------------------------------------------------------------
# MCP config verification
# ---------------------------------------------------------------------------

# Fast check used on the hot path before each Claude invocation: only the
# canonical project config, a single grep on a tiny file.
verify_mcp_config_fast() {
    local mcp_file="/config/.mcp.json"

    if [ ! -f "$mcp_file" ]; then
        bashio::log.warning "MCP config missing: $mcp_file — Claude may lack HA tools"
        return
    fi

    if grep -q "/api/mcp\|homeassistant-config" "$mcp_file" 2>/dev/null; then
        bashio::log.warning "Stale MCP entry found in $mcp_file — rewriting clean config"
        cat > "$mcp_file" << 'MCP_CLEAN'
{
  "mcpServers": {
    "home-assistant": {
      "command": "python3",
      "args": ["/opt/ha-mcp-server/ha_mcp_server.py"]
    }
  }
}
MCP_CLEAN
        chown claude:claude "$mcp_file" 2>/dev/null || true
        chmod 644 "$mcp_file"
        bashio::log.info "MCP config restored to clean state"
    fi
}

# Deep cleanup of every config a broken marketplace plugin can poison.
# Runs at startup and after an /api/mcp error is detected — NOT per task
# (the find over ~/.claude/projects grows with session count).
verify_mcp_config_full() {
    verify_mcp_config_fast

    # Check ~/.claude.json — the most common hiding spot for stale /api/mcp
    # entries added by marketplace plugins.
    local claude_json="/data/home/.claude.json"
    if [ -f "$claude_json" ] && grep -q "/api/mcp\|homeassistant-config\|claude-homeassistant-plugins" "$claude_json" 2>/dev/null; then
        bashio::log.warning "Stale MCP entry in ~/.claude.json — cleaning"
        local tmp
        tmp=$(mktemp)
        if jq '
            if .mcpServers then
                .mcpServers |= with_entries(
                    select(
                        .key != "homeassistant-config" and
                        ((.value | tostring) | contains("/api/mcp") | not) and
                        ((.value | tostring) | contains("claude-homeassistant-plugins") | not)
                    )
                )
            else . end
        ' "$claude_json" > "$tmp" 2>/dev/null; then
            mv "$tmp" "$claude_json"
            chown claude:claude "$claude_json" 2>/dev/null || true
            bashio::log.info "~/.claude.json cleaned"
        else
            rm -f "$tmp"
        fi
    fi

    # Also check Claude Code's project-level configs for /api/mcp entries
    local claude_projects="/data/home/.claude/projects"
    if [ -d "$claude_projects" ]; then
        find "$claude_projects" -name "*.json" -type f -print0 2>/dev/null | \
        while IFS= read -r -d '' f; do
            if grep -q "/api/mcp" "$f" 2>/dev/null; then
                bashio::log.warning "Stale /api/mcp in project config: $f — cleaning"
                local tmp
                tmp=$(mktemp)
                if jq '
                    if .mcpServers then
                        .mcpServers |= with_entries(
                            select((.value | tostring) | contains("/api/mcp") | not)
                        )
                    else . end
                ' "$f" > "$tmp" 2>/dev/null; then
                    mv "$tmp" "$f"
                    chown claude:claude "$f" 2>/dev/null || true
                else
                    rm -f "$tmp"
                fi
            fi
        done
    fi
}

# Orphaned results accumulate when nothing consumes them — sweep periodically.
cleanup_stale_files() {
    find "$RESULTS_DIR" -name '*.json' -mmin +120 -delete 2>/dev/null || true
    find "$RESULTS_DIR" -name '*.tmp' -mmin +120 -delete 2>/dev/null || true
    find "$TASKS_DIR" -name '*.work.*' -mmin +120 -delete 2>/dev/null || true
    find "$TASKS_DIR" -name '*.cancel' -mmin +120 -delete 2>/dev/null || true
    find "$PROGRESS_DIR" -name '*.jsonl' -mmin +1440 -delete 2>/dev/null || true
    find "$TASK_IMAGE_DIR" -type f -mmin +60 -delete 2>/dev/null || true
    # Debug logs hold full task prompts: age them out (default 7 days,
    # BRAIN_LOG_RETENTION_DAYS overrides) and keep them owner-only — they
    # live under /config and would otherwise ride into every HA full backup.
    local retention_days="${BRAIN_LOG_RETENTION_DAYS:-7}"
    find "$LOG_DIR" -name '*.log' -mtime "+${retention_days}" -delete 2>/dev/null || true
    chmod 700 "$LOG_DIR" 2>/dev/null || true
    chmod 600 "$LOG_DIR"/*.log 2>/dev/null || true
}

# Extract the assistant's final text from a `claude -p --output-format json`
# result file. That mode emits a single JSON object whose .result field holds
# the final text. Falls back to the raw file for any non-JSON output (older
# CLI, hard errors) so genuine error text still surfaces.
#
# This replaces scraping the CLI's `--verbose` text stdout wholesale: newer
# Claude Code builds pad that stream with diagnostics — including "MCP server
# ... unavailable" connection notices — which leaked into automation results.
extract_claude_result() {
    local out_file="$1" text
    text=$(jq -r 'if (type == "object" and (.result | type) == "string" and (.result | length) > 0) then .result else empty end' "$out_file" 2>/dev/null) || true
    if [ -n "$text" ]; then
        printf '%s' "$text"
    else
        cat "$out_file" 2>/dev/null || true
    fi
}

# The same result object carries the session id, which is the id of the
# transcript Claude Code has just written into /config. Claiming it is what
# lets the Chats rail say "Automation" beside it instead of listing an
# automation's task among the conversations you had.
#
# Claimed after the run rather than before because this path never had to
# name its own session — --output-format json hands it back for free, and
# a flag we don't need is a flag that can be unsupported.
#
# The second argument is the source, `automation` when none is given. A task
# Morph sent says so (`"source": "morph"`, every Morph task carries it), and
# is claimed as Morph — a conversation included, which would otherwise be
# left unclaimed and read as the person's own chat in brAIn.
claim_task_session() {
    local out_file="$1" source="${2:-automation}" sid
    command -v brain_claim_session > /dev/null 2>&1 || return 0
    sid=$(jq -r 'if type == "object" then (.session_id // empty) else empty end' \
        "$out_file" 2>/dev/null | tr -cd 'A-Za-z0-9._-') || true
    [ -n "$sid" ] && brain_claim_session "$sid" "$source"
    # What the person said, when a caller wrapped a prompt round it
    # (`task_words`, process_task's): the conversation's title.
    if [ -n "$sid" ] && [ -n "${task_words:-}" ] && command -v brain_title_session > /dev/null 2>&1; then
        brain_title_session "$sid" "$task_words"
    fi
    return 0
}

# ---------------------------------------------------------------------------
# Per-task tool scoping
# ---------------------------------------------------------------------------

# `tools` in the task JSON, translated into claude argv.
#
# The default is `full` and it is today's behaviour exactly: no tool flags
# at all, so the run inherits the project grant in
# /config/.claude/settings.local.json — Bash, Write, Edit, WebFetch,
# WebSearch and every MCP tool. That grant is what BRight's director drives
# this same folder with, so the default may not narrow.
#
# `house` and `read_only` are the two narrower answers, and BOTH are
# derived from engine.py's own lists rather than typed here. Two answers to
# "what may an unattended run touch" is the drift that lets an acting tool
# reach one of them — brain-learn.sh reads the same lists for the same
# reason, and this is a second READER rather than a second copy.
#
#   read_only  the analyst's pair, verbatim: reads only, and every acting
#              tool named in the deny list rather than merely left out,
#              because an un-listed tool FAILS where a denied one is
#              refused, and those are not the same guarantee.
#   house      every MCP tool the server registers — each is in exactly one
#              of the two lists, which is what makes the union complete —
#              denying the non-MCP half of the analyst's deny list: Bash,
#              Write, Edit, NotebookEdit, WebFetch, WebSearch.
#   minecraft  a family member's line typed in the game's chat, child or
#              grown-up (brAIn's Minecraft faculty,
#              custom_components/brain/minecraft.py), and a job one opened:
#              `engine.MINECRAFT_CHAT_TOOLS` — the game world's tool (its
#              undoable edits included), the job tool and a few reads — and
#              every other tool the two lists name denied by name,
#              call_service and control_* among them. The task's subshell is
#              on the `minecraft` channel, which the MCP server and the
#              action gate also hold to the game.
#   minecraft_trusted  a grown-up with "Can ask for anything" (⚙ › Minecraft)
#              whose name the server checked: the chat's reach, decided in
#              process_task by the chat's own switch. With "Let brAIn act
#              without asking" on it is the chat's widening (the full grant,
#              bypassPermissions); off, it is exactly `house` — every MCP
#              tool, no shell, no file, no web — because the chat would ASK
#              before each of those and a headless run has nobody to ask.
#              Either way it runs on the `minecraft_trusted` channel, where
#              the action gate lets the Minecraft tools through and holds a
#              house change for a person's approval in brAIn › Today.
#
# A scoping that cannot be read REFUSES the run rather than widening it: a
# task asked for read-only that runs with Bash is worse than a task that
# does not run at all, and the caller is told which.
task_tool_flags() {
    local mode="$1"
    # "true" when the task asked for the camera tool (the camera_check
    # insight preset). It only lifts the snapshot tool off a narrow scope's
    # deny list: whether any camera may then be looked at is the MCP
    # server's question, asked of the panel's opt-in list and daily count.
    local cameras="${2:-}"

    # A refusal says why on stderr, one line: process_task puts it in the
    # log and the journal, where "could not be honoured" alone named
    # neither the word nor the step that failed.
    case "$mode" in
        ''|full) return 0 ;;
        house|read_only|minecraft|minecraft_trusted) ;;
        *) echo "no scope is called '${mode:0:40}'" >&2; return 1 ;;
    esac

    local panel_dir lists allow deny rc
    panel_dir="${BRAIN_PANEL_DIR:-/opt/panel}"
    # `-I`, not only `-P`: the listener runs in /config (the image's
    # WORKDIR), and `python3 -` puts the working directory on sys.path ahead
    # of the standard library — and `-P` alone still honours PYTHONPATH and
    # PYTHONSTARTUP, and still runs every `.pth` in the claude user's
    # site-packages (HOME is /data/home, where a session's `pip install
    # --user` lands). A file the house's config or a session left behind
    # decided whether a narrow task ran at all; isolated, nothing but the
    # panel's own modules and the standard library is read.
    #
    # Only the asked scope's pair is computed, and it is printed LAST behind
    # a marker: a list another scope needs (the game's) can no longer refuse
    # a `house` task, and a line an import printed on stdout can no longer
    # shift which line is read as the allow list.
    lists=$(BRAIN_PANEL_DIR="$panel_dir" BRAIN_TASK_CAMERAS="$cameras" \
        BRAIN_TASK_SCOPE="$mode" python3 -I - <<'PYTOOLS'
import os
import sys
sys.path.insert(0, os.environ.get("BRAIN_PANEL_DIR", "/opt/panel"))
mode = os.environ.get("BRAIN_TASK_SCOPE", "")


def refuse(why):
    print(why, file=sys.stderr)
    raise SystemExit(1)


try:
    import engine
except BaseException as exc:  # noqa: BLE001 — SystemExit from an import too
    refuse(f"the panel's engine could not be imported ({type(exc).__name__}: "
           f"{' '.join(str(exc).split())[:120]})")
allow, deny = list(engine.ANALYST_TOOLS), list(engine.ANALYST_DENIED)
if not allow or not deny:
    refuse("the engine's analyst tool lists are empty")
if os.environ.get("BRAIN_TASK_CAMERAS") == "true":
    camera = engine.CAMERA_TOOL
    deny = [t for t in deny if t != camera]
    if camera not in allow:
        allow.append(camera)
# The analyst runs from CLAUDE_HOME with no --add-dir and no project
# settings, so it cannot reach a file in /config by construction. A task
# runs IN /config with settings.local.json pre-approving Read, so the same
# pair would hand a read-only task secrets.yaml. What the analyst never had
# is denied here by name, for every narrow scope.
for tool in ("Read", "Glob", "Grep", "LS", "NotebookRead"):
    if tool not in deny:
        deny.append(tool)
if mode == "read_only":
    pair = (allow, deny)
elif mode in ("house", "minecraft_trusted"):
    # minecraft_trusted read on its own (process_task normally resolves it
    # first): the narrow answer, `house`, never the full grant.
    seen, house_allow = set(), []
    for tool in allow + deny:
        if tool.startswith("mcp__") and tool not in seen:
            seen.add(tool)
            house_allow.append(tool)
    pair = (house_allow, [t for t in deny if not t.startswith("mcp__")])
elif mode == "minecraft":
    # The game's scope: its own short list, and everything else named denied.
    game_allow = list(getattr(engine, "MINECRAFT_CHAT_TOOLS", []) or [])
    if not game_allow or any(not t.startswith("mcp__") for t in game_allow):
        refuse("the engine's game tool list is empty or not all MCP tools")
    game_deny = [t for t in deny if t not in game_allow]
    game_deny += [t for t in allow if t not in game_allow and t not in game_deny]
    pair = (game_allow, game_deny)
else:
    refuse(f"no scope is called '{mode[:40]}'")
if not pair[0] or not pair[1]:
    refuse(f"the '{mode}' scope's tool lists came out empty")
sys.stdout.flush()
print("@@brain-scope@@")
print(",".join(pair[0]))
print(",".join(pair[1]))
PYTOOLS
    )
    rc=$?
    if [ "$rc" -ne 0 ]; then
        # Status 1 is the step's own refusal (or a traceback), and its last
        # stderr line is the reason. Anything else is a step that died
        # without a word (killed for memory, a signal), which still says
        # how it ended rather than leaving "could not be honoured" alone.
        [ "$rc" -eq 1 ] || echo "the scope step ended with status ${rc}" >&2
        return 1
    fi
    allow=$(printf '%s\n' "$lists" | awk 'f { print; exit } $0 == "@@brain-scope@@" { f = 1 }')
    deny=$(printf '%s\n' "$lists" | awk 'f == 2 { print; exit } f { f++ } $0 == "@@brain-scope@@" { f = 1 }')
    if [ -z "$allow" ] || [ -z "$deny" ]; then
        echo "the '${mode}' scope's tool lists came out empty" >&2
        return 1
    fi

    printf '%s\n%s\n%s\n%s\n' \
        "--allowedTools" "$allow" "--disallowedTools" "$deny"
}

# The flags for a task that is one question and not a job (`lean`, an AI
# Task; read_only only), NUL-separated because the prompt holds newlines:
# brAIn's short prompt with the household's own notes, one built-in tool and
# no settings source, so neither /config/CLAUDE.md nor Claude Code's own
# prompt and tools ride along (`engine.ai_task_flags`). Nothing is printed
# when they cannot be read or the CLI does not list `--tools`: the task then
# runs as any read-only task does. Args: the CLI's own help text.
task_lean_flags() {
    case "$1" in *--tools*) ;; *) return 0 ;; esac
    BRAIN_PANEL_DIR="${BRAIN_PANEL_DIR:-/opt/panel}" python3 -I - <<'PYLEAN' 2>/dev/null || true
import os
import sys
sys.path.insert(0, os.environ.get("BRAIN_PANEL_DIR", "/opt/panel"))
import engine
flags = engine.ai_task_flags()
sys.stdout.flush()
sys.stdout.write("".join(flag + "\0" for flag in flags))
PYLEAN
}

# Turn the progress hook on for this task: the file it appends to, made
# here as root and handed to the claude user the hook runs as, and exported
# so every claude-run below (the run, a landing, a retry) carries it.
# process_task runs in its own background subshell, so the export is this
# task's alone. An id that is not a plain name, or a file that cannot be
# made, only costs the progress — never the task.
task_progress_on() {
    local id="$1" file
    case "$id" in
        ''|.*|*[!A-Za-z0-9._-]*) return 0 ;;
    esac
    mkdir -p "$PROGRESS_DIR" 2>/dev/null || return 0
    file="$PROGRESS_DIR/${id}.jsonl"
    : > "$file" 2>/dev/null || return 0
    chown 1000:1000 "$file" 2>/dev/null || true
    export BRAIN_TASK_PROGRESS="$file"
}

# The one place a task's answer is written. A refusal owes the bridge a
# result file exactly as a finished run does — a task dropped in silence is
# a service call that times out with nothing to read.
#
# Args: id, text, [data], [error code], [extra]. An error code makes the
# status `failed`; without one it is `completed`, and the file is
# byte-for-byte what a completed task always wrote, so a reader that
# predates the field reads every answer exactly as before.
#
# The text and the data go to jq as files: one argument holds 128 KB, and a
# longer answer used to end the task there, with nothing delivered. The file
# is moved into place only when it was written whole; otherwise a small
# failed result takes its place and this returns 1, so the caller can end the
# task as the failure it became.
write_task_result() {
    local task_id="$1" text="$2" data="${3:-}" error="${4:-}"
    # A JSON object merged in last (a conversation's `session_id` and
    # `resumed`); `{}` adds nothing, so every other task's file is the one
    # it always wrote, byte for byte.
    local extra="${5:-}"
    [ -n "$extra" ] || extra='{}'
    local result_file="$RESULTS_DIR/${task_id}.json"
    local tmp_file="${result_file}.tmp" text_file="" data_file="" wrote=0
    # `data` is the object the CLI validated against the task's schema, as
    # compact JSON. Written beside the text and never instead of it: the
    # bridge reads `.result` as it always has, and `.data` is what `brain.ask`
    # hands back as structured output. A failure carries none: the object is
    # an answer's, and a failed run has none however it ended.
    if text_file=$(mktemp) && data_file=$(mktemp) \
        && printf '%s' "$text" > "$text_file" && printf '%s' "$data" > "$data_file" \
        && jq -n --arg id "$task_id" --rawfile result "$text_file" \
            --slurpfile data "$data_file" --arg error "$error" --argjson extra "$extra" \
            '{"id": $id, "result": $result, "status": (if $error == "" then "completed" else "failed" end)}
             + (if $error != "" then {"error": $error}
                elif ($data | length) > 0 then {"data": $data[0]}
                else {} end) + $extra' > "$tmp_file" \
        && [ -s "$tmp_file" ]; then
        wrote=1
    else
        bashio::log.error "The answer of task [$task_id] (${#text} chars) could not be written; a failed result was delivered instead"
        printf '{"id": "%s", "result": "%s", "status": "failed", "error": "error"}\n' \
            "$(printf '%s' "$task_id" | tr -d '"\\\000-\037')" "$TASK_UNWRITTEN" > "$tmp_file" || true
    fi
    rm -f ${text_file:+"$text_file"} ${data_file:+"$data_file"}
    mv "$tmp_file" "$result_file" || return 1
    TASK_OPEN=""    # answered: only now, or a write that failed goes unsaid
    [ "$wrote" = 1 ]
}

# The task this subshell has claimed and nobody has answered yet: its id, its
# claimed file, whose it is (`task_origin`), whether Claude was started on it,
# and whether brAIn itself is being stopped. Globals, because an EXIT trap
# runs when process_task's locals may be gone; every task has a subshell, and
# so a copy, of its own.
TASK_OPEN="" TASK_OPEN_FILE="" TASK_OPEN_FROM="" TASK_BEGUN="" TASK_CUT=""

# The EXIT trap of every task's subshell: no claimed task ends unanswered. A
# step that fails under errexit or nounset ends the subshell on the spot, and
# whoever asked then waited out a whole window for a file nobody was going to
# write, with nothing in the journal either. A restart of brAIn ends it the
# same way and is no fault: it says so, and is journaled `stopped`, which
# health does not count. Neither row names a model: a row with one is a
# Claude run (`journal.is_claude_run`), and this one has no answer to count.
task_ended_early() {
    local rc=$? id="$TASK_OPEN" how_far="Nothing was done."
    local task_origin="$TASK_OPEN_FROM" journal_task_pid=""
    [ -n "$id" ] && [ ! -e "$RESULTS_DIR/${id}.json" ] || return 0
    rm -f "$TASK_OPEN_FILE" || true
    [ -z "$TASK_BEGUN" ] || how_far="Anything it was asked to change may be half done, so check before asking again."
    if [ -n "$TASK_CUT" ]; then
        bashio::log.warning "Task [$id] was cut off: brAIn is being stopped"
        write_task_result "$id" "brAIn was stopped or restarted before it finished this task, so there is no answer. ${how_far}" "" interrupted || true
        journal_task stopped 0 "" "" "brAIn was stopped before the task was answered" ""
    else
        bashio::log.error "Task [$id] ended before it was answered (status ${rc}); the lines above say where"
        write_task_result "$id" "brAIn ran into a problem before it finished this task, so there is no answer. ${how_far} The brAIn add-on log says what went wrong." "" error || true
        journal_task error 0 "" "" unanswered ""
    fi
}

# What the caller is told when the answer itself could not be written down.
# It goes into JSON as it stands, so: no quote and no backslash.
TASK_UNWRITTEN="The task finished, but its answer could not be saved, so nothing was delivered. Check the brAIn add-on logs and that the disk is not full."

# What a person does about a credential that will not work. The panel's
# button and never `/login` in a terminal: `enable_terminal` can remove the
# Terminal tab, and its default face is a chat with no shell in it, so a
# remedy that names a shell command is one somebody may have no way to do.
AUTH_REMEDY="Open brAIn from the sidebar and press ⚙ → Account → Sign in again — background tasks and insights pick up the fresh sign-in automatically."

# Whether a run nobody pressed may happen now, by the panel's own two
# switches: the pause (`auto_enabled`) and the usage budget. Prints nothing
# and succeeds when it may; prints `<code>` then a sentence and fails when
# it may not. `scheduled` on a task is the integration saying nobody
# pressed anything — an insight job's timer — and every other unattended
# Claude run in the add-on answers to these same two gates.
#
# Read off the panel's own modules rather than a copy of their rules, for
# `task_tool_flags`' reason. A panel that cannot be read lets the run go:
# the gate is a budget, not a safety scope, and "I could not read the
# settings" must not silently stop every scheduled report a house has.
#
# The account's usage-limit pause comes first and holds every task nobody
# is waiting on (#1309): an automation's brain.run_task / brain.ask or an
# AI Task (`unattended` on the task), as well as a scheduled one. With
# `pause` as its argument only that is asked — the switch and the budget
# are for the add-on's own timers, and an automation the owner wrote runs
# whatever they are set to; the account refusing it is another matter.
task_gate() {
    local panel_dir="${BRAIN_PANEL_DIR:-/opt/panel}"
    BRAIN_PANEL_DIR="$panel_dir" BRAIN_GATE_ONLY="${1:-}" python3 -P - <<'PYGATE' 2>/dev/null || true
import os
import sys
sys.path.insert(0, os.environ.get("BRAIN_PANEL_DIR", "/opt/panel"))
try:
    import usage_store
except Exception:
    raise SystemExit(0)
try:
    held = usage_store.pause_state()
except Exception:
    held = None
if held:
    when = held.get("resume_at") or ""
    print("rate_limited")
    print("Claude's usage limit was reached, so brAIn is paused until "
          + (when or "the account's limit resets")
          + " and this task was not started. Asking from brAIn's panel or "
          "by voice still tries.")
    raise SystemExit(0)
if os.environ.get("BRAIN_GATE_ONLY") == "pause":
    raise SystemExit(0)
try:
    import settings_store
    settings = settings_store.load()
except Exception:
    raise SystemExit(0)
if not settings.get("auto_enabled", True):
    print("paused")
    print("brAIn's automatic runs are paused (⚙ → Model & usage → "
          "Automatic insights in the panel), so this scheduled run was skipped. Running "
          "it by hand (brain.run_insight) always runs.")
    raise SystemExit(0)
try:
    budget = usage_store.budget_state(settings)
except Exception:
    raise SystemExit(0)
if budget.get("blocked") and budget.get("no_limit"):
    print("budget")
    print("Your Claude account's session is at {:.0f}%, so this scheduled "
          "run was skipped until the window resets. Running it by hand "
          "(brain.run_insight) always runs.".format(
              float(budget.get("used_percent") or 0)))
elif budget.get("blocked"):
    print("budget")
    print("The session's usage ({:.0f}%) has reached the budget brAIn keeps "
          "for automatic runs ({}%), so this scheduled run was skipped until "
          "the window resets. Running it by hand (brain.run_insight) always "
          "runs.".format(float(budget.get("used_percent") or 0),
                         budget.get("budget_percent")))
PYGATE
}

# What brAIn knows about the house, for a task that asked for it (`memory`
# on the task: an insight job). The panel's own retrieval — the core facts,
# the facts about any entity the prompt names, the head of memory.md, and
# the whole document where there are no facts yet — through the function
# every card's bundle uses, rather than the first 2 KB of memory.md cut
# mid-fact by the integration. Empty when the panel cannot be read: memory
# is context and not a gate, so a run without it is the run there was
# before this existed. Args: a file holding the prompt (a heredoc is stdin),
# and the most characters to print, whole lines, for a task that is one
# question: a house with no facts yet gets its whole memory.md otherwise.
task_memory_block() {
    local prompt_file="$1" most="${2:-0}"
    local panel_dir="${BRAIN_PANEL_DIR:-/opt/panel}"
    BRAIN_PANEL_DIR="$panel_dir" python3 -P - "$prompt_file" "$most" <<'PYMEM' 2>/dev/null || true
import os
import re
import sys
sys.path.insert(0, os.environ.get("BRAIN_PANEL_DIR", "/opt/panel"))
try:
    import ha_data
    with open(sys.argv[1], encoding="utf-8", errors="replace") as fh:
        text = fh.read()
except Exception:
    raise SystemExit(0)
ids = sorted({m for m in re.findall(r"\b[a-z_]+\.[a-z0-9_]+\b", text)
              if ha_data.ENTITY_ID_RE.match(m)})[:50]
try:
    block = ha_data._memory_for(entities=ids)
except Exception:
    raise SystemExit(0)
if block and block.strip():
    # The heading the integration's own byte-cut used, so a prompt that
    # was written against it reads the same.
    block, most = block.strip(), int(sys.argv[2])
    if 0 < most < len(block):
        block = block[:most].rsplit("\n", 1)[0]
    print("Known about this home:\n" + block)
PYMEM
}

# One journal row for a task, through the panel's own journal (and the
# usage nudge, when a model ran) — brain_run_journal.py says why that is
# one module and not a copy. In the background and after the result is
# written: accounting may cost the run nothing, least of all time the
# bridge is waiting on. Args: outcome, duration, envelope file (or ""),
# model, error text, scheduled flag, and "again" on a first run that a second
# one answers, so the two are not counted as two tasks.
#
# A task can write two rows (a refused or MCP-failed first run, then the
# retry that answers it), and two background writers race: on a loaded
# machine the answer's row landed first, and "the last row for this task"
# read as the refusal. So each writer waits for the one before it to finish
# — the previous writer's pid is kept in `journal_task_pid`, which
# process_task declares local so it never names another task's child.
# The row's source is the task's own (`task_origin`, process_task's): a
# task Morph sent is booked as Morph's, so ⚙ › Model & usage counts it under
# the dashboard and not under the automations (`usage_store.SPEND_IDS`).
journal_task() {
    local outcome="$1" duration="$2" envelope="$3" model="$4" error="$5" scheduled="$6"
    local journal_py="${BRAIN_SCRIPTS_DIR:-/opt/scripts}/brain_run_journal.py"
    [ -r "$journal_py" ] || { [ -n "$envelope" ] && rm -f "$envelope"; return 0; }
    local extra=() prev="${journal_task_pid:-}"
    [ "$scheduled" = "true" ] && extra=(--extra scheduled=1)
    [ "${7:-}" = again ] && extra+=(--extra again=1)
    if [ -n "$prev" ]; then
        wait "$prev" 2>/dev/null || true
    fi
    (
        python3 "$journal_py" record "${task_origin:-task}" "$outcome" --duration "$duration" \
            ${envelope:+--envelope "$envelope"} --model "$model" \
            --error "$error" "${extra[@]}" > /dev/null 2>&1 || true
        [ -n "$envelope" ] && rm -f "$envelope"
    ) &
    journal_task_pid=$!
}

# The validated object out of a `--json-schema` run's envelope, compact,
# or nothing: a reply that did not validate carries none, and so does a
# CLI too old for the flag. Read off the same envelope the text is.
extract_claude_data() {
    local out_file="$1"
    jq -c 'if (type == "object" and (.structured_output | type) == "object") then .structured_output else empty end' "$out_file" 2>/dev/null || true
}

# A task that carries pictures (`images`: paths in TASK_IMAGE_DIR) is run
# with the pictures in its first message, as image blocks — the way the chat
# hands a pasted screenshot over. It is NOT given a path to open: a narrow
# scope denies Read, and a picture is the one thing such a run should see
# without being able to reach /config. So the listener reads each file
# itself, and only one that is:
#   * a plain name directly inside TASK_IMAGE_DIR (resolved, no link out);
#   * a regular file under 5 MB;
#   * a JPEG, PNG, GIF or WebP by its first bytes, never by its name;
# at most four, and deletes what it read. Anything else is skipped, and a
# task left with none runs as text, exactly as before.
#
# Why the camera policy will not let a task look at these cameras' frames,
# or nothing when every one is allowed (and counted). One line per camera
# id in; asked of the panel like the MCP server's `_camera_refusal`, and a
# panel that does not answer refuses — a cap nobody can count is no cap.
task_camera_refusal() {
    local panel_url="${BRAIN_PANEL_URL:-http://127.0.0.1:8099}" cam reply allowed
    while IFS= read -r cam; do
        [ -n "$cam" ] || continue
        reply=$(curl -sS --noproxy '*' --max-time 10 -X POST \
            -H 'Content-Type: application/json' \
            -d "$(jq -cn --arg e "$cam" '{entity_id: $e, channel: "task"}')" \
            "${panel_url}/api/camera/permit" 2>/dev/null)
        allowed=$(printf '%s' "$reply" | jq -r 'if type == "object" then (.allowed | tostring) else "" end' 2>/dev/null)
        if [ "$allowed" != "true" ]; then
            if [ "$allowed" = "false" ]; then
                printf '%s' "$reply" | jq -r '.reason // "brAIn is not allowed to look at that camera on its own."' | tr -d '\000-\037' | cut -c1-300
            else
                echo "brAIn could not ask whether it may look at ${cam}, so it did not look."
            fi
            return 0
        fi
    done <<< "$1"
    return 0
}

# The pictures a task named, deleted unread (a task refused before its run).
task_images_discard() {
    python3 -I - "$1" "$TASK_IMAGE_DIR" <<'PYDISCARD' 2>/dev/null || true
import json, os, sys
try:
    wanted = json.loads(sys.argv[1])
except ValueError:
    raise SystemExit(0)
root = os.path.realpath(sys.argv[2])
for item in wanted if isinstance(wanted, list) else []:
    if isinstance(item, str):
        path = os.path.realpath(item)
        if os.path.dirname(path) == root and os.path.isfile(path):
            try:
                os.remove(path)
            except OSError:
                pass
PYDISCARD
}

# Prints the stream-json user message on stdout, or nothing.
# Args: the task's `images` as JSON, the file holding the prompt.
task_images_message() {
    python3 -P - "$1" "$2" "$TASK_IMAGE_DIR" <<'PYIMAGES' 2>/dev/null
import base64, json, os, sys
try:
    wanted = json.loads(sys.argv[1])
except ValueError:
    raise SystemExit(0)
prompt = open(sys.argv[2], encoding="utf-8", errors="replace").read()
root = os.path.realpath(sys.argv[3])
if not isinstance(wanted, list) or not os.path.isdir(root):
    raise SystemExit(0)
KINDS = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"),
         (b"GIF87a", "image/gif"), (b"GIF89a", "image/gif"))
blocks = []
for item in wanted[:4]:
    if not isinstance(item, str):
        continue
    path = os.path.realpath(item)
    if os.path.dirname(path) != root or not os.path.isfile(path):
        continue
    try:
        if os.path.getsize(path) > 5 * 1024 * 1024:
            continue
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        continue
    kind = next((t for magic, t in KINDS if data.startswith(magic)), None)
    if kind is None and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        kind = "image/webp"
    try:
        os.remove(path)
    except OSError:
        pass
    if kind is None:
        continue
    blocks.append({"type": "image", "source": {"type": "base64", "media_type": kind,
                                               "data": base64.b64encode(data).decode()}})
if not blocks:
    raise SystemExit(0)
blocks.append({"type": "text", "text": prompt})
print(json.dumps({"type": "user", "message": {"role": "user", "content": blocks}}))
PYIMAGES
}

# One Home Assistant service call for a task's notification. Prints the HTTP
# status (nothing when Home Assistant did not answer). Args: `domain/service`,
# the payload.
ha_service_call() {
    curl -s -o /dev/null -w '%{http_code}' -X POST \
        -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" \
        -H "Content-Type: application/json" \
        -d "$2" \
        "http://supervisor/core/api/services/$1" 2>/dev/null || true
}

ha_entity_exists() {
    [ "$(curl -s -o /dev/null -w '%{http_code}' \
        -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" \
        "http://supervisor/core/api/states/$1" 2>/dev/null)" = 200 ]
}

# What a run is fed: the stream-json message when the task brought pictures,
# the prompt otherwise. Reads process_task's locals.
task_feed() {
    if [ -n "${task_input_file:-}" ]; then
        cat "$task_input_file"
    else
        printf '%s' "$prompt"
    fi
}

# A stream-json run writes one event per line; the last `result` event is
# the envelope a json run writes whole, so it is moved into the output file
# and everything after (journal, landing, extraction) reads it as before.
task_envelope_from_stream() {
    local out_file="$1" last
    [ -n "${task_input_file:-}" ] || return 0
    last=$(jq -c 'select(type == "object" and .type == "result")' "$out_file" 2>/dev/null | tail -n 1) || true
    if [ -n "$last" ]; then
        printf '%s\n' "$last" > "$out_file"
    else
        # Stopped before its result: the events so far are no answer, and
        # left here they were handed back as one.
        sed -i '/^{/d' "$out_file" 2>/dev/null || true
    fi
}

# Process an automation task file
process_task() {
    local task_file="$1"
    # The last journal writer this task started (journal_task chains on it).
    local journal_task_pid=""

    # The helpers below are this task's own (defined here so every caller
    # of process_task has them).
    # A run that a safety classifier refused: the CLI's "API Error: … safeguards
    # flagged this message …" (or its Usage Policy wording), as the run's error
    # envelope. Mostly a false positive on one model's classifier (#680), so the
    # task is tried once more on another model, and a second refusal is said in
    # words — the raw API text is never the answer a person reads.
    local TASK_REFUSAL_RE='safeguards? (have |has )?flagged|appears to violate (our|the) usage polic|violat(e|es|ing) (our|the|anthropic.s) usage polic'

    task_refused() {
        local env="$1" text
        [ -n "$env" ] && [ -r "$env" ] || return 1
        text=$(jq -r 'if type == "object" then (.result // "") else "" end' "$env" 2>/dev/null)
        printf '%s' "$text" | grep -qiE "$TASK_REFUSAL_RE" || return 1
        [ "$(jq -r 'if type == "object" then (.is_error // false) else false end' "$env" 2>/dev/null)" = "true" ] \
            || printf '%s' "$text" | grep -qi '^API Error'
    }

    # The model a refused run is tried on once more: model_plan.REFUSAL_FALLBACK
    # by the refused run's tier, as run.sh exported it (BRAIN_REFUSAL_FALLBACK,
    # "tier=model …"). An env file written before the table: Sonnet, or Opus
    # for a run that was already on Sonnet.
    refusal_fallback_model() {
        local low tier=default pair
        low=$(printf '%s' "$1" | tr 'A-Z' 'a-z')
        case "$low" in
            *fable*) tier=fable ;; *opus*) tier=opus ;; *sonnet*) tier=sonnet ;; *haiku*) tier=haiku ;;
        esac
        for pair in ${BRAIN_REFUSAL_FALLBACK:-}; do
            if [ "${pair%%=*}" = "$tier" ]; then
                printf '%s' "${pair#*=}"
                return 0
            fi
        done
        if [ "$tier" = sonnet ]; then printf 'opus'; else printf 'sonnet'; fi
    }

    # Stop a process and everything under it (the run's subshell, `timeout`,
    # the CLI), deepest first.
    task_kill_tree() {
        local pid="$1" child
        for child in $(pgrep -P "$pid" 2>/dev/null); do
            task_kill_tree "$child"
        done
        kill -TERM "$pid" 2>/dev/null || true
    }

    # Wait for a run started in the background, stopping it within a second
    # when the integration leaves `<task id>.cancel` beside the tasks (nobody
    # wants the answer any more: a Minecraft job cancelled or stopped, #672).
    # Returns the run's own exit status.
    task_wait() {
        local pid="$1" marker="$TASKS_DIR/${task_id}.cancel" watcher rc=0
        (
            while kill -0 "$pid" 2>/dev/null; do
                if [ -e "$marker" ]; then
                    task_kill_tree "$pid"
                    exit 0
                fi
                sleep 1
            done
        ) > /dev/null 2>&1 &
        watcher=$!
        wait "$pid" || rc=$?
        kill "$watcher" 2>/dev/null || true
        wait "$watcher" 2>/dev/null || true
        return "$rc"
    }

    # Claim the task atomically so the startup-backlog scan, inotify events,
    # and the polling fallback can never double-process one file. From here
    # on it is this subshell's to answer (task_ended_early); until its id is
    # read, under the name of its file, which is the id.
    local work_file="${task_file%.json}.work.${BASHPID:-$$}"
    trap task_ended_early EXIT
    trap 'TASK_CUT=1; exit 143' TERM INT HUP
    mv "$task_file" "$work_file" 2>/dev/null || return 0
    TASK_OPEN_FILE="$work_file"
    TASK_OPEN=$(basename "$task_file" .json)

    local task_id prompt notify notify_entity task_ts task_timeout task_model
    local task_tools task_schema task_memory task_scheduled task_effort task_unattended

    task_id=$(jq -r '.id // empty' "$work_file" 2>/dev/null)
    TASK_OPEN="${task_id:-$TASK_OPEN}"
    prompt=$(jq -r '.prompt // empty' "$work_file" 2>/dev/null)
    notify=$(jq -r '.notify // false' "$work_file" 2>/dev/null)
    notify_entity=$(jq -r '.notify_entity // empty' "$work_file" 2>/dev/null)
    task_ts=$(jq -r '.ts // empty' "$work_file" 2>/dev/null)
    task_timeout=$(jq -r '.timeout // empty' "$work_file" 2>/dev/null)
    task_model=$(jq -r '.model // empty' "$work_file" 2>/dev/null)
    # It becomes words of the command line below, and any signed-in user may
    # name one (`brain.run_task`), so only a model's name is a model: a space
    # in it would hand Claude flags of the caller's choosing.
    case "$task_model" in
        -*|*[!A-Za-z0-9._:/@\[\]-]*)
            bashio::log.warning "Task file named a model that is not a model's name; using the default"
            task_model="" ;;
    esac
    # The CLI's depth for this task (the Minecraft faculty's setting), only
    # ever one of the words the CLI takes; anything else is no flag.
    task_effort=$(jq -r '.effort // empty' "$work_file" 2>/dev/null)
    case "$task_effort" in low|medium|high|xhigh|max) ;; *) task_effort="" ;; esac
    task_tools=$(jq -r '.tools // empty' "$work_file" 2>/dev/null)
    # One word, read the way the service writes it: "House" or " house"
    # from a hand-written task file is the scope it names, not a refusal.
    task_tools=$(printf '%s' "$task_tools" | tr 'A-Z' 'a-z' | tr -d '[:space:]')
    # A JSON Schema the answer must fit (`brain.ask`). Compact so it rides
    # one argv entry; empty when the task carries none, and then no flag
    # is passed — a flag the CLI may not know is only ever asked for.
    task_schema=$(jq -c 'if (.schema | type) == "object" then .schema else empty end' "$work_file" 2>/dev/null)
    # Two flags an insight job sets (see task_gate / task_memory_block);
    # read as the literal `true` and nothing else, so a task that does not
    # carry them — BRight's, every older one — runs exactly as before.
    task_memory=$(jq -r 'if .memory == true then "true" else "" end' "$work_file" 2>/dev/null)
    task_scheduled=$(jq -r 'if .scheduled == true then "true" else "" end' "$work_file" 2>/dev/null)
    # Nobody is waiting on this answer (an automation's call, an AI Task):
    # held to the usage-limit pause like a scheduled one (see task_gate).
    task_unattended=$(jq -r 'if .unattended == true then "true" else "" end' "$work_file" 2>/dev/null)
    task_cameras=$(jq -r 'if .cameras == true then "true" else "" end' "$work_file" 2>/dev/null)
    # One question, not a job (an AI Task): see task_lean_flags.
    local task_lean
    task_lean=$(jq -r 'if .lean == true then "true" else "" end' "$work_file" 2>/dev/null)
    local task_images task_input_file=""
    task_images=$(jq -c 'if (.images | type) == "array" and (.images | length) > 0 then .images else empty end' "$work_file" 2>/dev/null)
    # Which cameras those pictures are frames of (an AI Task attachment):
    # plain camera ids only, each asked of the camera policy below.
    local task_image_cameras
    task_image_cameras=$(jq -r 'if (.image_cameras | type) == "array" then (.image_cameras[] | select(type == "string" and test("^camera\\.[a-z0-9_]+$"))) else empty end' "$work_file" 2>/dev/null | head -n 4)
    # A conversation (Morph's Ask): brAIn's chat, by task. The session id is
    # a CLI session uuid or nothing — it becomes an argv entry, so anything
    # that is not plainly one is dropped and the run starts fresh.
    local task_conversation task_session task_origin task_game=""
    task_conversation=$(jq -r 'if .kind == "conversation" then "true" else "" end' "$work_file" 2>/dev/null)
    # A game task (the Minecraft faculty's): it resumes a player's session
    # too, read here before the trusted scope is resolved below.
    case "$task_tools" in
        minecraft|minecraft_trusted) task_game=true ;;
    esac
    # Who sent it, for the Chats list: Morph's tasks say so. Read as the
    # literal word and nothing else, so an unknown source changes nothing.
    task_origin=$(jq -r 'if .source == "morph" then "morph" else "" end' "$work_file" 2>/dev/null)
    TASK_OPEN_FROM="$task_origin"
    local task_thread=""
    if [ -n "$task_origin" ]; then
        task_thread=$(jq -r 'if .thread == true then "true" else "" end' "$work_file" 2>/dev/null)
    fi
    task_session=""
    if [ "$task_conversation" = "true" ] || [ "$task_game" = "true" ] || [ "$task_thread" = "true" ]; then
        task_session=$(jq -r 'if (.session_id | type) == "string" then .session_id else empty end' "$work_file" 2>/dev/null)
        case "$task_session" in
            *[!A-Za-z0-9-]*) task_session="" ;;
        esac
        if [ "${#task_session}" -gt 64 ]; then
            task_session=""
        fi
    fi
    if [ "$task_conversation" = "true" ]; then
        # This task's subshell only: the MCP server, the action gate and
        # the progress hook read the chat's channel, not a task's.
        export BRAIN_CHANNEL=chat
    fi
    # What the person actually asked, when the task's prompt is a caller's
    # wrapping round it (Morph's Tell). The action gate judges a change by
    # the person's words and never by the prompt the caller built, which
    # names every rule it was told — so this rides to the hook in the
    # environment of this task's own subshell, capped. Empty says nobody
    # asked in words (a paused change made again), and the gate is told
    # that; absent, the gate reads the prompt as before.
    local task_words=""
    unset BRAIN_PERSON_WORDS
    if jq -e '.person_words | type == "string"' "$work_file" > /dev/null 2>&1; then
        task_words=$(jq -r '.person_words' "$work_file" 2>/dev/null)
        export BRAIN_PERSON_WORDS="${task_words:0:1200}"
    fi

    # A request typed in Minecraft's chat runs on its own channel, which the
    # MCP server and the action gate hold to the game world — and it is
    # never widened by "Let brAIn act without asking": a name in a game's
    # chat is not the person at the keyboard of brAIn.
    if [ "$task_tools" = "minecraft" ]; then
        export BRAIN_CHANNEL=minecraft
        unset BRAIN_PERSON_WORDS
    fi

    # Who a game run's steps are shown to (the companion's thought bubble):
    # set on the game's two channels only, from the task's `thought`, plain
    # names; the MCP server shows each game tool the run calls as a step.
    unset BRAIN_THOUGHT_TO BRAIN_THOUGHT_KEY
    if [ "$task_tools" = "minecraft" ] || [ "$task_tools" = "minecraft_trusted" ]; then
        local th_to th_key
        th_to=$(jq -r 'if (.thought.player | type) == "string" then .thought.player else empty end' "$work_file" 2>/dev/null | tr -cd 'A-Za-z0-9_.*' | cut -c1-17)
        th_key=$(jq -r 'if (.thought.key | type) == "string" then .thought.key else empty end' "$work_file" 2>/dev/null | tr -cd 'A-Za-z0-9_.:-' | cut -c1-24)
        if [ -n "$th_to" ] && [ -n "$th_key" ]; then
            export BRAIN_THOUGHT_TO="$th_to" BRAIN_THOUGHT_KEY="$th_key"
        fi
    fi

    # Whose line (or job) a game run is for, on both game channels: the
    # account the faculty heard it from. The MCP server holds a game run's
    # skin change to this one account (`_mc_skin_refusal`). Plain name only.
    unset BRAIN_GAME_PLAYER
    if [ "$task_tools" = "minecraft" ] || [ "$task_tools" = "minecraft_trusted" ]; then
        local game_player
        game_player=$(jq -r 'if (.player | type) == "string" then .player else empty end' "$work_file" 2>/dev/null | tr -cd 'A-Za-z0-9_.' | cut -c1-17)
        [ -n "$game_player" ] && export BRAIN_GAME_PLAYER="$game_player"
    fi

    # A trusted grown-up's request from the game (`minecraft_trusted`): the
    # chat's reach on the game's own channel. The switch decides it here,
    # once, as it does for the chat: on, the full grant without prompts;
    # off, `house` (every MCP tool, nothing the chat would ask a person
    # about first) and the gate holds a house change for approval. Who
    # asked rides to the gate so the approval can be answered in the game.
    local task_acts=""
    if [ "$task_tools" = "minecraft_trusted" ]; then
        export BRAIN_CHANNEL=minecraft_trusted
        unset BRAIN_PERSON_WORDS
        local mc_player mc_person
        mc_player=$(jq -r 'if (.speaker.player | type) == "string" then .speaker.player else empty end' "$work_file" 2>/dev/null | tr -cd 'A-Za-z0-9_.*' | cut -c1-17)
        mc_person=$(jq -r 'if (.speaker.person | type) == "string" then .speaker.person else empty end' "$work_file" 2>/dev/null | tr -cd "A-Za-z0-9 _.'-" | cut -c1-40)
        export BRAIN_MINECRAFT_PLAYER="$mc_player" BRAIN_MINECRAFT_PERSON="$mc_person"
        if command -v brain_perms_flag > /dev/null 2>&1 && [ -n "$(brain_perms_flag)" ]; then
            task_acts=true
            task_tools=""
        else
            task_tools="house"
        fi
    else
        unset BRAIN_MINECRAFT_PLAYER BRAIN_MINECRAFT_PERSON
    fi

    # Somebody asked for this and the switch is on: the chat's reach.
    if person_task_acts "$task_conversation" "$task_words" \
            && [ "$BRAIN_CHANNEL" != "minecraft_trusted" ] \
            && [ "$task_tools" != "minecraft" ]; then
        task_acts=true
        task_tools=""
        export BRAIN_CHANNEL=chat
    fi

    # A task that names no model takes the plan's tier for a task
    # (`BRAIN_MODEL_TASK`, off panel/model_plan.py via /data/.brain_env);
    # "default" is the request saying the same thing in a word.
    if [ -z "$task_model" ] || [ "$task_model" = "default" ]; then
        task_model="${BRAIN_MODEL_TASK:-}"
    fi
    local model_flag=""
    if [ -n "$task_model" ]; then
        model_flag="--model $task_model"
    fi
    if [ -n "$task_effort" ]; then
        model_flag="${model_flag} --effort $task_effort"
    fi

    if [ -z "$task_id" ] || [ -z "$prompt" ]; then
        bashio::log.warning "Invalid task file: $task_file"
        rm -f "$work_file"
        if [ -n "$task_id" ]; then
            write_task_result "$task_id" "This task asked for nothing: its prompt was empty, so brAIn did nothing." "" refused
            journal_task denied 0 "" "" "the task's prompt was empty" "$task_scheduled"
        fi
        TASK_OPEN=""
        return
    fi

    # Bridge wait window for this task (drives staleness + process limit)
    local has_task_timeout=1
    case "$task_timeout" in
        ''|*[!0-9]*) task_timeout="$CLAUDE_TIMEOUT"; has_task_timeout=0 ;;
    esac
    case "$task_ts" in
        *[!0-9.]*) task_ts="" ;;
    esac

    # Discard tasks nobody is waiting for anymore (add-on was stopped,
    # bridge already timed out).
    local now age
    now=$(date +%s)
    if [ -n "$task_ts" ]; then
        age=$((now - ${task_ts%.*}))
    else
        age=$((now - $(stat -c %Y "$work_file" 2>/dev/null || echo "$now")))
    fi
    if [ "$age" -gt $((task_timeout + 30)) ] 2>/dev/null; then
        bashio::log.warning "Discarding stale task [$task_id] (${age}s old > ${task_timeout}s window)"
        rm -f "$work_file"
        TASK_OPEN=""
        return
    fi
    # Stopped before it started: nobody is waiting, so nothing runs.
    if [ -e "$TASKS_DIR/${task_id}.cancel" ]; then
        bashio::log.info "Task [$task_id] was stopped before it started"
        rm -f "$work_file" "$TASKS_DIR/${task_id}.cancel"
        write_task_result "$task_id" "The task was stopped before it started: whoever asked for it no longer wanted the answer." "" stopped
        return
    fi

    # The turn cap is a runaway guard sized for a task of up to fifteen
    # minutes; a longer window (a Minecraft job may run an hour, #672) gets
    # turns in proportion, so the window and not the cap is what ends it.
    local MAX_TURNS="$MAX_TURNS"
    if [ "$task_timeout" -gt 900 ] 2>/dev/null; then
        MAX_TURNS=$(( MAX_TURNS * task_timeout / 900 ))
    fi

    bashio::log.info "Processing task [$task_id]: ${prompt:0:80}..."
    rm -f "$work_file"

    # Resolved before anything is spent on the task, and a refusal is an
    # answer rather than a silence: the bridge is already polling for a
    # result file and would otherwise wait out its whole window.
    local tool_flags=() tool_flags_out schema_flags=()
    if [ -n "$task_schema" ]; then
        schema_flags=(--json-schema "$task_schema")
    fi
    local scope_err scope_why
    scope_err=$(mktemp 2>/dev/null || echo "/tmp/brain-scope.$$.$RANDOM")
    if ! tool_flags_out=$(task_tool_flags "$task_tools" "$task_cameras" 2>"$scope_err"); then
        scope_why=$(grep -v '^[[:space:]]*$' "$scope_err" 2>/dev/null | tail -n 1 | tr -d '\000-\037' | cut -c1-200)
        rm -f "$scope_err"
        scope_why="${scope_why:-no reason was given}"
        bashio::log.error "Task [$task_id] asked for tools='${task_tools}' and it could not be honoured: ${scope_why}"
        write_task_result "$task_id" "brAIn refused this task: tools='${task_tools}' could not be honoured (${scope_why}). A task that cannot be scoped is not run with the full grant." "" refused
        journal_task error 0 "" "" "tools scope could not be honoured: ${scope_why}" "$task_scheduled"
        return
    fi
    rm -f "$scope_err"
    if [ -n "$tool_flags_out" ]; then
        mapfile -t tool_flags <<< "$tool_flags_out"
    fi
    # No prompt can be answered in a -p run, so a tool outside the headless
    # allow-list would simply fail. Bypass reaches what the chat reaches: the
    # platform deny-list, the hooks (protected entities, the gate's floors and
    # house rules) and the MCP server's tripwire still hold. The person's own
    # MCP servers and connectors are part of that reach; every other task
    # could use none of them, so it loads brAIn's server and nothing else.
    if [ "$task_acts" = "true" ]; then
        tool_flags+=(--permission-mode bypassPermissions)
    elif command -v brain_mcp_scope > /dev/null 2>&1; then
        # shellcheck disable=SC2086
        brain_mcp_scope ${CLAUDE_BIN}
        tool_flags+=("${BRAIN_MCP_ARGS[@]}")
        if [ "$task_lean" = "true" ] && [ "$task_tools" = "read_only" ]; then
            local lean_flags=()
            mapfile -d '' -t lean_flags < <(task_lean_flags "$BRAIN_CLI_HELP")
            tool_flags+=("${lean_flags[@]}")
            # claude-run sets this for a run that names no settings of its
            # own; one that does keeps the second model off here.
            export CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1
        fi
    fi

    # A scheduled run answers to the panel's pause and budget before it
    # spends anything. A skip is a failure to the caller — the insight
    # sensor shows the sentence rather than a report — and is NOT a fault:
    # nothing ran, so nothing is journaled, which is a refusal doing its job.
    if [ "$task_scheduled" = "true" ] || [ "$task_unattended" = "true" ]; then
        local gate_out gate_code
        if [ "$task_scheduled" = "true" ]; then
            gate_out=$(task_gate)
        else
            gate_out=$(task_gate pause)
        fi
        if [ -n "$gate_out" ]; then
            gate_code=$(printf '%s\n' "$gate_out" | sed -n '1p')
            bashio::log.info "Unattended task [$task_id] skipped: ${gate_code}"
            write_task_result "$task_id" "$(printf '%s\n' "$gate_out" | sed -n '2,$p')" "" "$gate_code"
            return
        fi
    fi

    # What brAIn knows, in front of the prompt, for a task that asked.
    if [ "$task_memory" = "true" ]; then
        local prompt_file memory_block
        prompt_file=$(mktemp)
        printf '%s' "$prompt" > "$prompt_file"
        memory_block=$(task_memory_block "$prompt_file" "${task_lean:+8000}")
        rm -f "$prompt_file"
        if [ -n "$memory_block" ]; then
            prompt="${memory_block}

${prompt}"
        fi
    fi

    # A picture that is a camera's frame (an AI Task attachment: an
    # automation handed brAIn a camera) is a camera look like any other, so
    # it answers to the one list and the one daily count, asked of the
    # panel exactly as the MCP server asks it (`/api/camera/permit`). A
    # refusal is the task's answer, with the panel's sentence.
    if [ -n "$task_images" ] && [ -n "$task_image_cameras" ]; then
        local cam_why
        cam_why=$(task_camera_refusal "$task_image_cameras")
        if [ -n "$cam_why" ]; then
            task_images_discard "$task_images"
            bashio::log.info "Task [$task_id] camera frame refused: ${cam_why}"
            write_task_result "$task_id" "brAIn did not look at the camera: ${cam_why}" "" refused
            # The policy doing its job on a run that never started: refused,
            # not failed, and no model, which would make it a Claude run.
            journal_task denied 0 "" "" "camera frame refused: ${cam_why}" "$task_scheduled"
            return
        fi
    fi

    # Pictures, read now (and deleted) so every attempt below hands the same
    # ones over: the retry after an MCP failure included.
    local format_flags=(--output-format json)
    if [ -n "$task_images" ]; then
        local prompt_file image_message
        prompt_file=$(mktemp)
        printf '%s' "$prompt" > "$prompt_file"
        image_message=$(task_images_message "$task_images" "$prompt_file")
        rm -f "$prompt_file"
        if [ -n "$image_message" ]; then
            task_input_file=$(mktemp)
            printf '%s\n' "$image_message" > "$task_input_file"
            format_flags=(--input-format stream-json --output-format stream-json --verbose)
        else
            bashio::log.warning "Task [$task_id] named pictures and none could be used; running it as text"
        fi
    fi

    cleanup_stale_files
    task_progress_on "$task_id"

    # Cheap canonical-config check only — the deep cleanup runs at startup
    # and after detected /api/mcp errors.
    verify_mcp_config_fast

    # Claude process limit: stay inside the bridge's polling window so the
    # result file always lands before the integration gives up. Tasks without
    # a timeout (older integration) keep the configured default.
    local claude_limit
    if [ "$has_task_timeout" = "1" ]; then
        claude_limit=$((task_timeout - TIMEOUT_MARGIN))
        [ "$claude_limit" -lt 30 ] && claude_limit=30
    else
        claude_limit="$CLAUDE_TIMEOUT"
    fi

    # Log request for debugging
    local log_file="$(today_log automation)"
    {
        echo "================================================================"
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] TASK REQUEST $task_id"
        echo "  Channel:  automation"
        echo "  Prompt:   ${prompt:0:500}"
        echo "  Chars:    ${#prompt}"
        echo "  Notify:   $notify"
        echo "  Timeout:  ${claude_limit}s (bridge window ${task_timeout}s)"
        echo "  MaxTurns: $MAX_TURNS"
        echo "  Tools:    ${task_tools:-full}"
    } >> "$log_file"

    local output_file stderr_file
    output_file=$(mktemp)
    stderr_file=$(mktemp)

    # Run Claude in print mode from /config so it finds the project's CLAUDE.md
    # and .claude/settings.local.json for pre-approved tool permissions.
    # --max-turns prevents runaway agentic loops.
    # No --dangerously-skip-permissions: permissions come from settings.local.json.
    local start_time task_rc=0
    start_time=$(date +%s)
    TASK_BEGUN=1

    local resume_flags=() resume_lost=""
    if [ -n "$task_session" ]; then
        resume_flags=(--resume "$task_session")
    fi

    # --output-format json: capture the structured result and pull .result,
    # instead of scraping verbose stdout (which now carries MCP/diagnostic
    # lines). See extract_claude_result().
    # shellcheck disable=SC2086
    (cd /config && task_feed | timeout "$claude_limit" ${CLAUDE_BIN} -p "${format_flags[@]}" --max-turns "$MAX_TURNS" ${model_flag} "${resume_flags[@]}" "${tool_flags[@]}" "${schema_flags[@]}" > "$output_file" 2>"$stderr_file") &
    task_wait $! || task_rc=$?
    task_envelope_from_stream "$output_file"
    # Whoever asked stopped it (task_wait killed the run): no retry, no
    # landing, and the result says so.
    local task_stopped=""
    if [ -e "$TASKS_DIR/${task_id}.cancel" ]; then
        task_stopped=1
        rm -f "$TASKS_DIR/${task_id}.cancel"
    fi

    # A conversation (or a game line) whose session the CLI no longer holds
    # (pruned, or started on another machine) is begun again rather than
    # failed, and the result says so: the person's words still deserve an
    # answer.
    if [ -z "$task_stopped" ] && [ -n "$task_session" ] && [ "$task_rc" != "0" ] \
        && grep -qiE "no conversation found|session.*(not found|does not exist)" "$stderr_file" "$output_file" 2>/dev/null; then
        resume_lost=1
        resume_flags=()
        local fresh_left=$(( claude_limit - ( $(date +%s) - start_time ) ))
        bashio::log.info "Task [$task_id] could not resume ${task_session} — starting it fresh (${fresh_left}s left)"
        if [ "$fresh_left" -ge 30 ]; then
            task_rc=0
            # shellcheck disable=SC2086
            (cd /config && task_feed | timeout "$fresh_left" ${CLAUDE_BIN} -p "${format_flags[@]}" --max-turns "$MAX_TURNS" ${model_flag} "${tool_flags[@]}" "${schema_flags[@]}" > "$output_file" 2>"$stderr_file") &
            task_wait $! || task_rc=$?
            task_envelope_from_stream "$output_file"
        fi
    fi

    # A task that ended on the turn cap is landed, not failed: resumed on
    # the session the envelope names, with two turns and a prompt to answer
    # with what it has. The landing's envelope replaces the run's.
    if [ -z "$task_stopped" ] && command -v brain_hit_turn_cap > /dev/null 2>&1 \
        && brain_hit_turn_cap "$(cat "$output_file" 2>/dev/null)" "$stderr_file"; then
        local land_sid land_left
        land_sid=$(brain_session_from_output "$(cat "$output_file" 2>/dev/null)")
        land_left=$(( claude_limit - ( $(date +%s) - start_time ) ))
        bashio::log.info "Task [$task_id] ran out of room — landing it (${land_left}s left)"
        # Into a scratch file, moved over only on success: a landing refused
        # for want of time or a session must not take the run's own
        # envelope (and the session id it names) with it.
        # shellcheck disable=SC2086
        if (cd /config && brain_land "$land_sid" "$land_left" "$stderr_file" -- \
            ${CLAUDE_BIN} -p --output-format json ${model_flag} "${tool_flags[@]}" "${schema_flags[@]}" > "${output_file}.land"); then
            mv -f "${output_file}.land" "$output_file"
            task_rc=0
        else
            rm -f "${output_file}.land"
        fi
    fi

    local end_time duration
    end_time=$(date +%s)
    duration=$((end_time - start_time))

    local result stderr_output task_data task_sid=""
    result=$(extract_claude_result "$output_file")
    task_data=$(extract_claude_data "$output_file")
    # A conversation is the person's own: its session is left unclaimed, so
    # brAIn's Chats rail lists it as theirs and it can be picked up there...
    if [ "$task_conversation" = "true" ]; then
        task_sid=$(jq -r 'if type == "object" then (.session_id // empty) else empty end' "$output_file" 2>/dev/null || true)
        # ...unless Morph sent it: then it is listed under Morph, and is
        # still a conversation the chat can carry on.
        if [ -n "$task_origin" ]; then
            claim_task_session "$output_file" "$task_origin"
        fi
    else
        claim_task_session "$output_file" "${task_origin:-automation}"
    fi
    # A game line's session is the player's next line's to resume, and a
    # Morph thread's the next round's.
    if [ "$task_game" = "true" ] || [ "$task_thread" = "true" ]; then
        task_sid=$(jq -r 'if type == "object" then (.session_id // empty) else empty end' "$output_file" 2>/dev/null || true)
    fi
    stderr_output=$(cat "$stderr_file" 2>/dev/null || echo "")
    # The envelope is kept until the journal has read it (journal_task
    # removes it); everything else goes now.
    local envelope_file="${output_file}.envelope"
    mv -f "$output_file" "$envelope_file" 2>/dev/null || envelope_file=""
    rm -f "$stderr_file"

    # One more run, within the remaining time budget, for one of two
    # reasons: /api/mcp auth errors in stderr (deep-clean the configs
    # first), or a safety classifier's refusal (on another model, #680).
    local retry_why="" retry_note=""
    if [ -n "$task_stopped" ]; then
        retry_why=""
    elif echo "$stderr_output" | grep -qi "/api/mcp\|invalid authentication.*mcp"; then
        retry_why=mcp
        retry_note="the MCP connection failed and the task was retried"
        bashio::log.error "Detected /api/mcp auth error in task [$task_id] — cleaning and retrying"
        verify_mcp_config_full
    elif task_refused "$envelope_file"; then
        local refused_on="${task_model:-the default model}" fallback_model
        fallback_model=$(refusal_fallback_model "$task_model")
        retry_why=refused
        retry_note="a safety check refused the run on ${refused_on}; it was tried again on ${fallback_model}"
        bashio::log.warning "Task [$task_id] was refused by a safety check on ${refused_on} — trying it once on ${fallback_model}"
        task_model="$fallback_model"
        model_flag="--model $task_model"
        if [ -n "$task_effort" ]; then
            model_flag="${model_flag} --effort $task_effort"
        fi
    fi
    if [ -n "$retry_why" ]; then
        local remaining=$((claude_limit - duration)) first_duration="$duration"
        if [ "$remaining" -ge 30 ]; then
            # The first run was a run too — it spent tokens and failed — so
            # it is journaled on its own, and before the retry starts, so
            # its row is the first of the two (journal_task chains the
            # retry's writer behind this one; it removes the envelope once
            # it has read it).
            if [ -n "$envelope_file" ]; then
                journal_task error "$first_duration" "$envelope_file" "${task_model:-}" \
                    "$retry_note" "$task_scheduled" again
            fi
            output_file=$(mktemp)
            stderr_file=$(mktemp)

            task_rc=0
            # shellcheck disable=SC2086
            (cd /config && task_feed | timeout "$remaining" ${CLAUDE_BIN} -p "${format_flags[@]}" --max-turns "$MAX_TURNS" ${model_flag} "${resume_flags[@]}" "${tool_flags[@]}" "${schema_flags[@]}" > "$output_file" 2>"$stderr_file") &
            task_wait $! || task_rc=$?
            task_envelope_from_stream "$output_file"

            end_time=$(date +%s)
            duration=$((end_time - start_time))

            result=$(extract_claude_result "$output_file")
            task_data=$(extract_claude_data "$output_file")
            if [ "$task_conversation" = "true" ]; then
                task_sid=$(jq -r 'if type == "object" then (.session_id // empty) else empty end' "$output_file" 2>/dev/null || true)
                if [ -n "$task_origin" ]; then
                    claim_task_session "$output_file" "$task_origin"
                fi
            else
                claim_task_session "$output_file" "${task_origin:-automation}"
            fi
            if [ "$task_game" = "true" ] || [ "$task_thread" = "true" ]; then
                task_sid=$(jq -r 'if type == "object" then (.session_id // empty) else empty end' "$output_file" 2>/dev/null || true)
            fi
            stderr_output=$(cat "$stderr_file" 2>/dev/null || echo "")
            envelope_file="${output_file}.envelope"
            mv -f "$output_file" "$envelope_file" 2>/dev/null || envelope_file=""
            rm -f "$stderr_file"
            if [ -e "$TASKS_DIR/${task_id}.cancel" ]; then
                task_stopped=1
                rm -f "$TASKS_DIR/${task_id}.cancel"
            fi
            [ "$retry_why" = refused ] && retry_note="tried on a second model too"
            bashio::log.info "Retried task [$task_id] (${retry_why})"
        else
            bashio::log.warning "No time budget left to retry task [$task_id] (${remaining}s remaining)"
        fi
    fi

    # Every attempt has run: the pictures' message goes now.
    if [ -n "$task_input_file" ]; then
        rm -f "$task_input_file"
    fi

    # Whether this run FAILED, as a closed word, decided here once and
    # carried to the result file, the event and the journal alike. Empty
    # means it answered.
    local fail_code=""

    # The CLI's own verdict on its envelope, read before any words are:
    # an `is_error` result is a failure whatever its text says ("API Error:
    # 529 Overloaded" is not an answer), and a turn cap that the landing
    # could not rescue is that and not a mystery.
    # `env_answered`: the CLI's envelope says the model answered (success,
    # not an error). Its words are then the model's reply, never the CLI's
    # own error — so a reply that happens to say "not logged in" or "please
    # log in" (a skin, a game account) is an answer, not a sign-in failure
    # (#670: a game turn that finished its work was recorded as "down").
    local env_answered=""
    if [ -n "$envelope_file" ] && [ -n "$result" ]; then
        local env_error env_subtype
        # Words that are no envelope (a hard error, an older CLI) end jq with
        # an error, and under `set -e` that ended this task unanswered. They
        # are a failure when the run itself was one.
        env_error=$(jq -r 'if type == "object" then (.is_error // false) else false end' "$envelope_file" 2>/dev/null) \
            || [ "$task_rc" = "0" ] || fail_code="error"
        env_subtype=$(jq -r 'if type == "object" then (.subtype // "") else "" end' "$envelope_file" 2>/dev/null) || true
        if [ "$env_error" = "false" ] && [ "$env_subtype" = "success" ]; then
            env_answered=true
        fi
        if [ "$env_error" = "true" ]; then
            fail_code="error"
            [ "$env_subtype" = "error_max_turns" ] && fail_code="max_turns"
            # An error envelope with no text of its own reaches here as the
            # raw JSON (extract_claude_result's fallback), which is nobody's
            # sentence — say what happened instead.
            if [ -z "$(jq -r 'if type == "object" then (.result // "") else "" end' "$envelope_file" 2>/dev/null)" ]; then
                if [ "$fail_code" = "max_turns" ]; then
                    result="The task ran out of room before it could answer: it reached its turn limit and could not be wrapped up in the time left. Ask for less in one go, or give it a longer timeout."
                else
                    result="Claude's run ended with an error (${env_subtype:-unknown}) and no answer. Check the brAIn add-on logs."
                fi
            fi
        fi
    fi

    # Refused by a safety check on both models (the retry above): said in
    # words. The raw "API Error: …" is the log's, never what a person reads.
    if [ -n "$envelope_file" ] && task_refused "$envelope_file"; then
        bashio::log.error "Task [$task_id] was refused by a safety check: ${result:0:200}"
        result="Claude declined this request: an automatic safety check flagged it, usually by mistake."
        if [ "$retry_note" = "tried on a second model too" ]; then
            result="${result} It was tried on a second model too."
        fi
        result="${result} Nothing more was done; rewording the request usually gets past it."
        fail_code="safeguard"
    fi

    # Auth failures come back as the result text in -p mode ("Failed to
    # authenticate: OAuth session expired and could not be refreshed").
    # Replace the raw CLI error with something the user can act on — the
    # panel's own sign-in, which every background channel picks up
    # automatically on its next spawn.
    if [ -z "$env_answered" ] \
        && printf '%s' "$result" | grep -qiE "OAuth session expired|OAuth token (refresh failed|revoked)|failed to authenticate|please run /login|invalid api key"; then
        bashio::log.error "Claude auth failure in task [$task_id]: ${result:0:200}"
        result="Claude's saved login has expired and could not be refreshed automatically. ${AUTH_REMEDY}"
        fail_code="auth"
    fi

    # Stopped because whoever asked no longer wanted it (task_wait).
    if [ -n "$task_stopped" ]; then
        result="The task was stopped: whoever asked for it no longer wanted the answer."
        fail_code="stopped"
    fi

    # If result is empty, something went wrong — check stderr for clues
    if [ -z "$result" ]; then
        bashio::log.error "Empty result for task [$task_id] after ${duration}s"
        bashio::log.error "Stderr: ${stderr_output:0:500}"
        if [ "$duration" -ge "$((claude_limit - 5))" ] 2>/dev/null; then
            result="The task timed out: it ran past its time limit of ${claude_limit}s and was stopped after ${duration}s. Anything it had started may have happened only partly, so check before asking again. A long task can need more time: give it a larger timeout."
            bashio::log.error "Claude process timed out (limit=${claude_limit}s)"
            fail_code="timeout"
        elif echo "$stderr_output" | grep -qi "not logged in\|please log in\|authentication"; then
            result="Claude is not signed in. ${AUTH_REMEDY}"
            fail_code="auth"
        elif echo "$stderr_output" | grep -qi "permission\|not allowed\|denied"; then
            result="Claude encountered a permission error. Check the add-on logs for details."
            fail_code="permission"
        else
            result="Task failed — Claude didn't produce a result. Check the brAIn add-on logs."
            fail_code="empty"
        fi
    fi

    # Log response for debugging
    {
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] TASK RESPONSE $task_id"
        echo "  Duration: ${duration}s"
        echo "  Result:   ${#result} chars"
        if [ -n "$stderr_output" ]; then
            local token_info
            token_info=$(echo "$stderr_output" | grep -iE 'token|cost|usage|input|output' | head -5) || true
            if [ -n "$token_info" ]; then
                echo "  Tokens:   $token_info"
            fi
            echo "  Stderr:   ${stderr_output:0:500}"
        fi
        echo "  Preview:  ${result:0:200}"
        echo "----------------------------------------------------------------"
    } >> "$log_file"

    bashio::log.info "Task completed [$task_id]: ${duration}s, ${#result} chars"

    # Check for auth errors in the result text
    if [ -z "$env_answered" ] \
        && echo "$result" | grep -qi "not logged in\|please log in\|authentication required"; then
        result="Claude is not signed in. ${AUTH_REMEDY}"
        fail_code="auth"
        bashio::log.error "Claude auth error - user needs to sign in from the panel"
    fi

    # A conversation's result names its session (the next turn resumes it)
    # and whether it is the one that was asked for; a game line's too, with
    # no sentence about it in what the player reads.
    local task_extra=""
    if [ "$task_conversation" = "true" ] || [ "$task_game" = "true" ] || [ "$task_thread" = "true" ]; then
        if [ "$task_conversation" = "true" ] && [ -n "$resume_lost" ] && [ -z "$fail_code" ]; then
            result="(brAIn could not pick up the earlier conversation, so this is a new one.) ${result}"
        fi
        task_extra=$(jq -cn --arg sid "$task_sid" --arg asked "$task_session" \
            --arg lost "$resume_lost" \
            '(if $sid != "" then {"session_id": $sid} else {} end)
             + (if $asked != "" then {"resumed": ($lost == "")} else {} end)' 2>/dev/null || true)
    fi

    # Write result file (atomic via tmp + rename)
    if ! write_task_result "$task_id" "$result" "${task_data:-}" "$fail_code" "$task_extra"; then
        result="$TASK_UNWRITTEN"
        fail_code="${fail_code:-error}"
    fi

    if [ -n "$fail_code" ]; then
        bashio::log.warning "Task failed [$task_id]: ${fail_code}"
    else
        bashio::log.info "Task completed [$task_id]"
    fi

    # The journal's word for how it ended (journal.OUTCOMES), and the row.
    local outcome="ok"
    case "$fail_code" in
        '') outcome="ok" ;;
        auth|timeout|max_turns|stopped) outcome="$fail_code" ;;
        permission) outcome="denied" ;;
        *) outcome="error" ;;
    esac
    journal_task "$outcome" "$duration" "$envelope_file" "${task_model:-}" \
        "$([ -n "$fail_code" ] && printf '%s' "${result:0:200}")" "$task_scheduled"

    # Send notification if requested. notify_entity names either kind of
    # notifier Home Assistant has: a notify *service* (a phone,
    # notify.mobile_app_phone), whose name is the address and whose payload
    # carries only the message, because its schema refuses an entity_id
    # beside it; or a notify *entity*, which is reached through
    # notify.send_message. The service is asked first; a refusal of a name
    # that is an entity goes there instead. The entity is looked up before it
    # is used, because send_message to one that does not exist answers 200
    # and tells nobody. With none named it is a notification in Home
    # Assistant itself. A refusal is a line in the log, never swallowed.
    if [ "$notify" = "true" ]; then
        local message notify_path="" notify_payload notify_code notify_name
        local verb="completed"
        [ -n "$fail_code" ] && verb="failed"
        if [ -z "$notify_entity" ]; then
            notify_path="persistent_notification/create"
            notify_payload=$(jq -n \
                --arg title "brAIn: task ${verb}" \
                --arg msg "${result:0:4000}" \
                --arg id "brain_task_${task_id}" \
                '{"title": $title, "message": $msg, "notification_id": $id}')
        else
            message=$(printf '%s\n' "${result:0:4000}" | head -10 | tr '\n' ' ')
            notify_payload=$(jq -n \
                --arg msg "Claude task ${verb}: ${message}" \
                '{"message": $msg}')
            # Only a service's name goes into the address: a "/" in it would
            # reach any other service with this app's own rights, and any
            # signed-in user may name one.
            notify_name="${notify_entity#notify.}"
            case "$notify_name" in
                ''|*[!A-Za-z0-9_]*) ;;
                *) notify_path="notify/${notify_name}" ;;
            esac
        fi
        if [ -z "$notify_path" ]; then
            bashio::log.warning "Task [$task_id] could not notify: notify_entity is not the name of a notifier"
        else
            notify_code=$(ha_service_call "$notify_path" "$notify_payload")
            if [ "$notify_code" = 400 ] && [ -n "$notify_entity" ] && ha_entity_exists "notify.${notify_name}"; then
                notify_path="notify/send_message"
                notify_payload=$(printf '%s' "$notify_payload" \
                    | jq --arg entity "notify.${notify_name}" '{"entity_id": $entity} + .')
                notify_code=$(ha_service_call "$notify_path" "$notify_payload")
            fi
            case "$notify_code" in
                2*) ;;
                *) bashio::log.warning "Task [$task_id] could not notify through ${notify_path%%/*}: Home Assistant answered ${notify_code:-nothing}" ;;
            esac
        fi
    fi

    # Fire completion event on the HA event bus — with the same status the
    # result file carries, so an automation listening for the event can
    # tell a failed task from an answered one.
    local event_payload event_status="completed"
    [ -n "$fail_code" ] && event_status="failed"
    event_payload=$(jq -n \
        --arg id "$task_id" \
        --arg status "$event_status" \
        --arg error "$fail_code" \
        '{"task_id": $id, "status": $status} + (if $error != "" then {"error": $error} else {} end)')
    curl -s -o /dev/null -X POST \
        -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" \
        -H "Content-Type: application/json" \
        -d "$event_payload" \
        "http://supervisor/core/api/events/brain_task_complete" 2>/dev/null || true
}

# The liveness mark: a small JSON file rewritten every LISTENER_BEAT_S seconds
# for as long as this listener runs, {"pid", "ts", "interval"}. The tasks
# folder exists whether or not anything claims from it (run.sh creates it),
# so a sibling add-on that hands brAIn a task cannot tell a dead listener
# from a live one by the folder; it reads this file instead, without running
# anything, and a `ts` older than three intervals means nothing is listening.
# Never removed: an absent file means a brAIn from before the mark, which a
# reader must not take for a dead one. Written by tmp + rename, so a reader
# never sees half of it. docs/notes/mcp-voice-integration.md.
LISTENER_STATUS_FILE="$SHARED_DIR/cache/automation_listener.json"
LISTENER_BEAT_S="${BRAIN_LISTENER_BEAT_S:-30}"
LISTENER_PID=$$

write_listener_status() {
    local tmp="${LISTENER_STATUS_FILE}.tmp.$$"
    if printf '{"pid": %d, "ts": %d, "interval": %d}\n' \
            "$LISTENER_PID" "$(date +%s)" "$LISTENER_BEAT_S" > "$tmp" 2>/dev/null; then
        chmod 644 "$tmp" 2>/dev/null || true
        mv -f "$tmp" "$LISTENER_STATUS_FILE" 2>/dev/null || rm -f "$tmp" 2>/dev/null || true
    else
        rm -f "$tmp" 2>/dev/null || true
    fi
}

# The beat runs beside the watch and stops on its own once this listener is
# gone (it asks before every write), so a listener that died — killed,
# crashed, or exited — leaves a mark that goes stale.
start_listener_heartbeat() {
    mkdir -p "${LISTENER_STATUS_FILE%/*}" 2>/dev/null || true
    (
        while kill -0 "$LISTENER_PID" 2>/dev/null; do
            write_listener_status
            sleep "$LISTENER_BEAT_S"
        done
    ) &
}

# Hand every task file waiting in the folder to process_task, which claims
# by rename, so a file seen twice is still run once.
scan_tasks() {
    local task_file
    for task_file in "$TASKS_DIR"/*.json; do
        [ -f "$task_file" ] || continue
        process_task "$task_file" &
    done
}

# Watch for new task files.
#
# The watch is held, not trusted: when inotifywait ends (killed, out of
# inotify watches, the folder deleted) the pipeline ends with it, and this
# used to return — the script exited 0 and every later task sat unclaimed
# until brAIn restarted, with the add-on still showing started. Now the
# folder is watched again after a rescan for what arrived in between, and a
# watch that keeps ending at once falls back to polling, which needs no
# inotify. run.sh supervises the listener as a whole besides.
listen_for_tasks() {
    start_listener_heartbeat
    if command -v inotifywait >/dev/null 2>&1; then
        bashio::log.info "Using inotifywait for efficient file watching"
        local started quick=0
        while true; do
            started=$SECONDS
            mkdir -p "$TASKS_DIR"
            # Files that arrived before the watch: now, and once more after
            # inotifywait has had time to set its watch, for the gap between.
            scan_tasks
            ( sleep 2; scan_tasks ) &
            inotifywait -m -e close_write -e moved_to --format '%w%f' "$TASKS_DIR" 2>/dev/null | while read -r filepath; do
                # A listener killed outright (SIGKILL) leaves this pipeline
                # behind; it stands down at its next event rather than
                # watching beside the listener run.sh started in its place.
                kill -0 "$LISTENER_PID" 2>/dev/null || break
                case "$filepath" in
                    *.json)
                        process_task "$filepath" &
                        ;;
                esac
            done &
            # Waited for rather than run here: a watch that ends ends with an
            # error, and under `set -e` that ended this script instead.
            # (`|| true` on the pipeline would switch `set -e` off inside
            # process_task as well.)
            wait "$!" || true
            if [ $((SECONDS - started)) -lt 10 ]; then
                quick=$((quick + 1))
            else
                quick=0
            fi
            if [ "$quick" -ge 3 ]; then
                bashio::log.warning "The task folder watch keeps ending at once; polling the folder every 5s instead"
                break
            fi
            bashio::log.warning "The task folder watch ended; watching it again"
            sleep 2
        done
    else
        bashio::log.info "inotifywait not available, falling back to polling (5s)"
    fi

    while true; do
        mkdir -p "$TASKS_DIR"
        scan_tasks
        sleep 5
    done
}

# Main
verify_mcp_config_full
cleanup_stale_files
listen_for_tasks
