#!/bin/bash

# What the terminal actually launches.
#
# Its whole job is one question: is there a conversation waiting to be
# picked up? The panel's chat tab writes one here when you press "Continue
# in the terminal", so the terminal opens *inside* that conversation rather
# than opening fresh and leaving you to paste a resume command — which is
# the difference between two views of one Claude Code and two Claude Codes.
#
# The handoff is a file rather than injected keystrokes because the terminal
# may be running an interactive REPL, a shell, or nothing at all, and typing
# into whichever of those happens to be in front is a guess. A file is read
# at exactly one moment, by exactly the process that can act on it.
#
# It expires. A stale id would silently reopen last week's conversation the
# next time the add-on restarted, which is worse than starting fresh.
#
# Every other argument is passed through to claude-run. The permissions
# flag is NOT one of them any more: it is decided HERE, when the session
# starts, from the switch's current value (brain-permissions.sh) — the flag
# used to be baked into the command ttyd was started with at boot, so
# "Let brAIn act without asking" needed an add-on restart to reach a new
# session, and a window the chat opened on a handoff never carried it at
# all. A flag handed in by an older launch command is dropped and decided
# again, so what the switch says now is the only answer.

set -uo pipefail

HANDOFF_FILE="${BRAIN_TERMINAL_HANDOFF:-/data/terminal-handoff.json}"
HANDOFF_MAX_AGE=600     # seconds
CLAUDE_RUN="${BRAIN_CLAUDE_RUN:-/usr/local/bin/claude-run}"

perms_lib="${BRAIN_PERMS_LIB:-/opt/scripts/brain-permissions.sh}"
if [ ! -r "$perms_lib" ]; then
    perms_lib="$(dirname "${BASH_SOURCE[0]}")/brain-permissions.sh"
fi

# `--handoff <path>`: the one request this window was opened for. The panel
# writes one file per request (terminal-handoff-<nonce>.json) and names it
# here, so two Asks in quick succession each open on their own words — a
# single fixed file was a race between them. Only a file of that name beside
# the fixed one is taken; anything else is ignored and the fixed file (what
# a terminal opened directly, or an older panel, leaves) is read instead.
# `--no-handoff`: the session picker's launches. A window a person started
# from the picker is not the one an Ask was waiting for, so it leaves the
# waiting request where the window opened for it will look.
args=()
handoff_arg=""
expect_handoff=0
no_handoff=0
for arg in "$@"; do
    if [ "$expect_handoff" = 1 ]; then
        handoff_arg="$arg"
        expect_handoff=0
        continue
    fi
    case "$arg" in
        --handoff) expect_handoff=1 ;;
        --no-handoff) no_handoff=1 ;;
        --dangerously-skip-permissions) ;;
        *) args+=("$arg") ;;
    esac
done
if [ -n "$handoff_arg" ]; then
    case "$(basename -- "$handoff_arg")" in
        terminal-handoff-*.json)
            if [ "$(dirname -- "$handoff_arg")" = "$(dirname -- "$HANDOFF_FILE")" ]; then
                HANDOFF_FILE="$handoff_arg"
            fi
            ;;
    esac
fi
# No library is no flag: a session that cannot ask the switch asks you.
if [ -r "$perms_lib" ]; then
    # shellcheck disable=SC1090
    . "$perms_lib"
    perms_flag=$(brain_perms_flag)
    if [ -n "$perms_flag" ]; then
        args=("$perms_flag" ${args[@]+"${args[@]}"})
    fi
fi
# brAIn's identity, the same appended prompt the panel's chat ran with
# (server.TERMINAL_PROMPT_FILE, rewritten every time the panel opens a
# window). A file that is not there is a terminal with /config/CLAUDE.md
# alone, which is what it was before.
prompt_file="${BRAIN_TERMINAL_PROMPT_FILE:-/data/brain-terminal-prompt.md}"
if [ -s "$prompt_file" ] && [ -r "$prompt_file" ]; then
    args+=(--append-system-prompt "$(cat "$prompt_file")")
fi
# The same settings the chat's process is spawned with
# (server.TERMINAL_SETTINGS_FILE, written beside the prompt from the one
# definition the chat reads): the UserPromptSubmit hook that hands each
# message the facts matching it, the chat's model and the platform
# deny-list. Passed only when it parses — a CLI handed settings it cannot
# read refuses to start, and a terminal that does not open is worse than one
# without the facts.
settings_file="${BRAIN_TERMINAL_SETTINGS_FILE:-/data/brain-terminal-settings.json}"
if [ -s "$settings_file" ] && [ -r "$settings_file" ] \
        && python3 -c 'import json, sys; json.load(open(sys.argv[1]))' \
            "$settings_file" >/dev/null 2>&1; then
    args+=(--settings "$(cat "$settings_file")")
fi
set -- ${args[@]+"${args[@]}"}

resume_id=""
first_prompt=""

if [ "$no_handoff" = 0 ] && [ -r "$HANDOFF_FILE" ]; then
    # Consume it first, whatever happens next: a handoff that fails to
    # launch must not be retried forever.
    handoff=$(cat "$HANDOFF_FILE" 2>/dev/null)
    rm -f "$HANDOFF_FILE"

    # A handoff missing its ts must read as too old, not abort the shell:
    # an empty substitution inside $(( )) is an arithmetic error, and this
    # script opening is the terminal session starting.
    ts=$(printf '%s' "$handoff" \
        | sed -n 's/.*"ts"[[:space:]]*:[[:space:]]*\([0-9]*\).*/\1/p')
    age=$(( $(date +%s) - ${ts:-0} ))
    candidate=$(printf '%s' "$handoff" \
        | sed -n 's/.*"session_id"[[:space:]]*:[[:space:]]*"\([A-Za-z0-9._-]*\)".*/\1/p')

    # What to say first, when the panel opened this window to talk about
    # something (a card pressed and held, Discuss on a finding). Base64 so
    # the words survive any quote or newline they carry; it is handed to
    # the CLI as its first message, never run as a command.
    prompt_b64=$(printf '%s' "$handoff" \
        | sed -n 's/.*"prompt_b64"[[:space:]]*:[[:space:]]*"\([A-Za-z0-9+\/=]*\)".*/\1/p')

    if [ "$age" -ge 0 ] && [ "$age" -le "$HANDOFF_MAX_AGE" ]; then
        if [ -n "$candidate" ]; then
            resume_id="$candidate"
            echo "Opening that conversation…"
        fi
        if [ -n "$prompt_b64" ]; then
            first_prompt=$(printf '%s' "$prompt_b64" | base64 -d 2>/dev/null)
        fi
    fi
fi

if [ -n "$first_prompt" ]; then
    # A message opening with "-" would be read as a flag; a leading space
    # keeps it a message and costs the conversation nothing.
    case "$first_prompt" in -*) first_prompt=" $first_prompt" ;; esac
    set -- "$@" "$first_prompt"
fi

# The person at the terminal may read the household's past conversations
# (`search_conversations`, which asks for this grant and not only for the
# channel: `chat` also marks phone replies and tasks). Set here, for the
# terminal's own Claude, and nowhere a task or a listener starts one. The
# panel's key goes with it (its routes ask for it, #1931): read with the
# shell's own redirection from the root-only file the panel writes, so it is
# never on a command line, and handed to Claude in the environment. Before
# either launch below: a conversation Continue handed over (`--resume`) is
# the person's terminal as much as a fresh one is.
export BRAIN_CONVERSATIONS=1
conv_key_file="${BRAIN_CONVERSATIONS_KEY_FILE:-/run/brain-conversations.key}"
if [ -r "$conv_key_file" ]; then
    read -r BRAIN_CONVERSATIONS_KEY < "$conv_key_file" || true
    export BRAIN_CONVERSATIONS_KEY
fi

# Which conversation this window holds, on the window itself (#1915): the
# panel reads `@brain_session` to know a conversation is open here, so the
# chat brings this window forward or takes the conversation back instead of
# resuming it a second time beside it. The terminal's first window, which
# ttyd starts, was the one window that never said. A new conversation gets
# its id here (`--session-id`) so it can be said before the CLI starts; a
# `-c`/`-r` launch from the picker picks its own, and the SessionStart hook
# (`brain-chat-context.py --session-start`) tags it, and any /resume or
# /clear after, once the CLI knows. Only on the terminal's own tmux (this
# script runs as root there); anywhere else the tmux call fails quietly.
# `@brain_start` marks the window as one this script runs in: only such a
# window (or one the panel opened) is ever listed, retagged by the hook or
# handed back to the chat, never somebody's own shell.
tag_window() {
    [ -n "${TMUX:-}" ] && [ -n "${TMUX_PANE:-}" ] || return 0
    tmux set-option -w -t "$TMUX_PANE" @brain_start 1 >/dev/null 2>&1 || true
    if [ -n "$1" ]; then
        tmux set-option -w -t "$TMUX_PANE" @brain_session "$1" >/dev/null 2>&1 || true
    else
        tmux set-option -w -u -t "$TMUX_PANE" @brain_session >/dev/null 2>&1 || true
    fi
}
picks_its_own=0
for arg in "$@"; do
    case "$arg" in
        -c|--continue|-r|--resume|--resume=*|--session-id|--session-id=*) picks_its_own=1 ;;
    esac
done
new_session() {
    new_id=""
    [ "$picks_its_own" = 1 ] || new_id=$(cat /proc/sys/kernel/random/uuid 2>/dev/null || true)
    tag_window "$new_id"
}

if [ -n "$resume_id" ]; then
    tag_window "$resume_id"
    # --resume can fail (the CLI pruned it, or it is from an incompatible
    # version). Falling through to a normal session beats a terminal that
    # exits on open.
    "$CLAUDE_RUN" --resume "$resume_id" "$@" && exit 0
    echo "That conversation could not be resumed — starting a new session."
fi

new_session
if [ -n "$new_id" ]; then
    exec "$CLAUDE_RUN" --session-id "$new_id" "$@"
fi
exec "$CLAUDE_RUN" "$@"
