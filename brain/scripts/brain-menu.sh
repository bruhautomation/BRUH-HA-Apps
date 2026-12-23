#!/bin/bash

# brAIn - Enhanced Session Picker
# Adds background task support, multi-session via tmux windows

TMUX_SESSION_NAME="claude"

# Every session this picker starts must stand in the same directory as the
# panel's chat terminal. Claude Code files conversations under
# ~/.claude/projects/<escaped-cwd>/ and only lists the ones belonging to the
# directory you are in, so a mismatch here is what makes "resume" not show
# the conversation you just had in the other tab. It is also what makes
# /config/CLAUDE.md and /config/.claude/settings.local.json apply.
CLAUDE_PROJECT_DIR="${CLAUDE_PROJECT_DIR:-/config}"

# The permissions flag is read when a session STARTS, from the switch's
# current value ("Let brAIn act without asking", brain-permissions.sh) —
# not once when this picker opens, and not from a value frozen at boot, so
# turning the switch on or off in ⚙ reaches the next session without an
# add-on restart.
#
# The default is empty — prompt for permission — and it has to be, in both
# directions. This read used to default to --dangerously-skip-permissions
# and take the env file's value with `${BRAIN_CLAUDE_PERMS_FLAG:-$PERMS_FLAG}`,
# which fails open twice over:
#
#   * a missing env file silently meant "skip every prompt", so the safe
#     state depended on a file existing, and
#   * `:-` cannot tell empty from unset — and run.sh writes exactly
#     `export BRAIN_CLAUDE_PERMS_FLAG=""` when the option is OFF. So the
#     substitution fired on the *normal* path and the picker skipped every
#     prompt no matter what the option said.
#
# A security default may only fail closed. The library prints the flag only
# for a switch file that says exactly `bypass` (or, with no file at all, a
# boot value that is exactly the flag); anything else — and no library at
# all — means prompt.
PERMS_FLAG=""
if [ -r /data/.brain_env ]; then
    # shellcheck disable=SC1091
    source /data/.brain_env
fi
PERMS_LIB="${BRAIN_PERMS_LIB:-/opt/scripts/brain-permissions.sh}"
if [ ! -r "$PERMS_LIB" ]; then
    PERMS_LIB="$(dirname "${BASH_SOURCE[0]}")/brain-permissions.sh"
fi
if [ -r "$PERMS_LIB" ]; then
    # shellcheck disable=SC1090
    source "$PERMS_LIB"
fi

# A conversation the picker starts is a terminal conversation, so it starts
# the way every other one does: through brain-terminal-start, which reads
# the permission switch as the session starts and adds brAIn's appended
# prompt and the chat's settings (the per-message facts hook, the model).
# `--no-handoff` leaves a request an Ask is waiting on for the window opened
# for it. A command typed into "Custom" and a background task are the
# person's own `claude-run` and stay that.
TERMINAL_START="${BRAIN_TERMINAL_START:-/usr/local/bin/brain-terminal-start}"

current_perms() {
    PERMS_FLAG=""
    if declare -F brain_perms_flag >/dev/null 2>&1; then
        PERMS_FLAG=$(brain_perms_flag)
    fi
}

# Below the env file's source, like every other BRAIN_* read: the override
# is a test's, and reading it above the source is the ordering
# TestBrainEnvIsSourcedBeforeItIsRead exists to catch.
TASK_DIR="${BRAIN_TASK_DIR:-/data/tasks}"
mkdir -p "$TASK_DIR"

show_banner() {
    clear
    echo "╔══════════════════════════════════════════════════════════════╗"
    echo "║             brAIn                           ║"
    echo "║             Enhanced Session Picker                        ║"
    echo "╚══════════════════════════════════════════════════════════════╝"
    echo ""
}

# run.sh starts this picker inside tmux, in a session of its own
# (`claude-picker`), and tmux refuses to attach or start a session from
# inside one. So there a session starts in this window, in the picker's
# place: when it ends the window closes, and the terminal shows the picker
# again. Everything below that names $TMUX_SESSION_NAME is for a picker
# run outside tmux, and names it exactly (`=`): a bare name also matches
# `claude-picker`, and killing that closed the picker itself.
in_tmux() {
    [ -n "${TMUX:-}" ]
}

# start_session <command>: does not return.
start_session() {
    if in_tmux; then
        sleep 1
        cd "$CLAUDE_PROJECT_DIR" 2>/dev/null || true
        exec bash -c "exec $1"
    fi

    if check_existing_session; then
        echo "   (closing previous session)"
        tmux kill-session -t "=$TMUX_SESSION_NAME" 2>/dev/null
    fi

    sleep 1
    exec tmux new-session -s "$TMUX_SESSION_NAME" -c "$CLAUDE_PROJECT_DIR" "$1"
}

check_existing_session() {
    in_tmux && return 1
    tmux has-session -t "=$TMUX_SESSION_NAME" 2>/dev/null
}

count_tmux_windows() {
    if check_existing_session; then
        tmux list-windows -t "=$TMUX_SESSION_NAME" 2>/dev/null | wc -l
    else
        echo "0"
    fi
}

show_running_tasks() {
    local tasks
    tasks=$(ls "$TASK_DIR"/*.running 2>/dev/null | wc -l)
    if [ "$tasks" -gt 0 ]; then
        echo "  Background tasks running: $tasks"
        ls "$TASK_DIR"/*.running 2>/dev/null | while read -r f; do
            local name
            name=$(basename "$f" .running)
            echo "    - $name"
        done
        echo ""
    fi
}

show_menu() {
    echo "Choose your session type:"
    echo ""

    if check_existing_session; then
        local windows
        windows=$(count_tmux_windows)
        echo "  0) Reconnect to existing session ($windows window(s))"
        echo ""
    fi

    echo "  1) New interactive session (default)"
    echo "  2) Continue most recent conversation (-c)"
    echo "  3) Resume from conversation list (-r)"
    echo "  4) Custom Claude command (manual flags)"
    if in_tmux; then
        echo "  5) New session in a window of its own"
    else
        echo "  5) New window in existing session"
    fi
    echo "  6) Background task (Claude works autonomously)"
    echo "  7) Authentication helper"
    echo "  8) Bash shell"
    echo "  9) HA Tools menu"
    echo "  q) Exit"
    echo ""

    show_running_tasks
}

get_user_choice() {
    local choice
    local default="1"

    if check_existing_session; then
        default="0"
    fi

    printf "Enter your choice (default: %s): " "$default" >&2
    read -r choice

    if [ -z "$choice" ]; then
        choice="$default"
    fi

    choice=$(echo "$choice" | tr -d '[:space:]')
    echo "$choice"
}

attach_existing_session() {
    echo "Reconnecting to existing Claude session..."
    sleep 1
    exec tmux attach-session -t "=$TMUX_SESSION_NAME"
}

launch_claude_new() {
    echo "Starting new Claude session..."
    start_session "${TERMINAL_START} --no-handoff"
}

launch_claude_continue() {
    echo "Continuing most recent conversation..."
    start_session "${TERMINAL_START} --no-handoff -c"
}

launch_claude_resume() {
    echo "Opening conversation list..."
    start_session "${TERMINAL_START} --no-handoff -r"
}

launch_claude_custom() {
    echo ""
    echo "Enter your Claude command:"
    echo "Available flags: -c (continue), -r (resume), -p (print), --model, etc."
    echo -n "> claude "
    read -r custom_args

    if [ -z "$custom_args" ]; then
        launch_claude_new
    else
        # Validate: only allow flags and simple arguments (no shell metacharacters)
        if echo "$custom_args" | grep -qE '[;&|$`\\()\{}<>!]'; then
            echo "Error: Shell metacharacters are not allowed in arguments."
            echo "Only Claude CLI flags and their values are permitted."
            sleep 2
            return
        fi

        echo "Running: claude $custom_args"
        start_session "claude-run $custom_args"
    fi
}

launch_new_window() {
    if in_tmux; then
        # Beside this one, which stays the picker.
        tmux new-window -c "$CLAUDE_PROJECT_DIR" "${TERMINAL_START} --no-handoff"
        return
    fi

    if ! check_existing_session; then
        echo "No existing session. Starting new session..."
        start_session "${TERMINAL_START} --no-handoff"
    fi

    echo "Opening new Claude window in existing session..."
    tmux new-window -t "=$TMUX_SESSION_NAME:" -c "$CLAUDE_PROJECT_DIR" "${TERMINAL_START} --no-handoff"
    sleep 1
    exec tmux attach-session -t "=$TMUX_SESSION_NAME"
}

launch_background_task() {
    current_perms
    echo ""
    echo "Enter a prompt for Claude to work on in the background:"
    echo "(Claude will work autonomously and save output to /data/tasks/)"
    echo ""
    echo -n "> "
    read -r task_prompt

    if [ -z "$task_prompt" ]; then
        echo "No prompt provided"
        sleep 1
        return
    fi

    local task_id
    task_id="task_$(date +%s)"
    local task_file="$TASK_DIR/${task_id}"

    echo "Starting background task: $task_id"
    touch "${task_file}.running"

    # Run Claude in background with the prompt
    (
        claude-run ${PERMS_FLAG} -p "$task_prompt" > "${task_file}.output" 2>&1
        rm -f "${task_file}.running"
        touch "${task_file}.done"
        echo "Task $task_id completed at $(date)" >> "${task_file}.output"
    ) &

    echo "Task $task_id started in background"
    echo "Output will be saved to: ${task_file}.output"
    echo "Check status: ls /data/tasks/"
    echo ""
    printf "Press Enter to continue..." >&2
    read -r
}

launch_auth_helper() {
    echo "Starting authentication helper..."
    sleep 1
    exec /opt/scripts/brain-auth-helper.sh
}

launch_bash_shell() {
    echo "Dropping to bash shell..."
    in_tmux || echo "Tip: Run 'tmux new-session -A -s claude \"claude\"' to start with persistence"
    sleep 1
    exec bash
}

show_ha_tools_menu() {
    clear
    echo "╔══════════════════════════════════════════════════════════════╗"
    echo "║             Home Assistant Tools                           ║"
    echo "╚══════════════════════════════════════════════════════════════╝"
    echo ""
    echo "  1) Reload automations"
    echo "  2) Reload scripts"
    echo "  3) Reload all configurations"
    echo "  4) Validate configuration"
    echo "  5) View core logs"
    echo "  6) View error logs"
    echo "  7) Regenerate Claude context"
    echo "  8) Undo Claude's file edits"
    echo "  9) Back to main menu"
    echo ""
    printf "Choice: " >&2
    read -r ha_choice

    case "$ha_choice" in
        1) ha reload automations ;;
        2) ha reload scripts ;;
        3) ha reload all ;;
        4) ha reload check ;;
        5) ha log core -n 50 ;;
        6) ha log errors ;;
        7) ha context ;;
        8) brain undo ;;
        9) return ;;
        *) echo "Invalid choice" ;;
    esac

    echo ""
    printf "Press Enter to continue..." >&2
    read -r
}

# Main execution flow
main() {
    while true; do
        show_banner
        show_menu
        choice=$(get_user_choice)

        case "$choice" in
            0)
                if check_existing_session; then
                    attach_existing_session
                else
                    echo "No existing session found"
                    sleep 1
                fi
                ;;
            1) launch_claude_new ;;
            2) launch_claude_continue ;;
            3) launch_claude_resume ;;
            4) launch_claude_custom ;;
            5) launch_new_window ;;
            6) launch_background_task ;;
            7) launch_auth_helper ;;
            8) launch_bash_shell ;;
            9) show_ha_tools_menu ;;
            q|Q) echo "Goodbye!"; exit 0 ;;
            *)
                echo ""
                echo "Invalid choice: '$choice'"
                printf "Press Enter to continue..." >&2
                read -r
                ;;
        esac
    done
}

trap 'echo ""; exit 0' EXIT INT TERM

main "$@"
