#!/bin/bash
# brain-run-source — the shell half of panel/run_sources.py.
#
# Sourced, not run: it is a library, not a command. Background callers that
# drive `claude -p` from /config use it to mint a session id and claim it,
# so the Chats rail can say who a conversation belongs to instead of
# showing a person their own chats buried in machine ones.
#
#   source /opt/scripts/brain-run-source.sh
#   sid=$(brain_new_session memory)      # "" if uuids aren't available
#   [ -n "$sid" ] && args=(--session-id "$sid")
#
# Every failure here is silent and returns empty: this is bookkeeping about
# a run, and it must never be the reason the run doesn't happen.

BRAIN_RUN_SOURCES="${BRAIN_RUN_SOURCES:-/data/run-sources.jsonl}"

# Kept in step with SOURCES in panel/run_sources.py. An unknown source is
# refused here rather than written and silently ignored on the way out.
# card/fix/doctor/replay/triage/resident/maintenance/gate/followup are claimed by
# engine._run_cli rather than any shell caller, but both halves have to
# agree on what a valid source IS.
_brain_known_source() {
    case "$1" in
        voice|automation|morph|memory|study|card|fix|doctor|replay|triage|resident|maintenance|gate|followup) return 0 ;;
        *) return 1 ;;
    esac
}

# Claim an id we already have (the assist listener mints its own, so that
# the conversation_id -> session mapping stays its business, not ours).
# A voice run's third argument is who is asking, one of
# brain_voice_context.ASKED_BY (any other word is not written): claimed
# again on a later turn only when that is somebody else.
brain_claim_session() {
    local sid="$1" source="$2" asked=""
    case "${3:-}" in
        satellite|dialog|user|automation) asked=",\"asked_by\":\"$3\"" ;;
    esac
    [ -n "$sid" ] || return 0
    _brain_known_source "$source" || return 0
    mkdir -p "$(dirname "$BRAIN_RUN_SOURCES")" 2>/dev/null || return 0
    if [ $# -ge 3 ]; then
        case "$(grep -F "{\"id\":\"$sid\"" "$BRAIN_RUN_SOURCES" 2>/dev/null | tail -n 1)" in
            *"\"source\":\"$source\""*${asked:-[0-9]}"}") return 0 ;;
        esac
    fi
    # The braces are load-bearing. `cmd >> file 2>/dev/null` silences the
    # COMMAND's stderr, but a redirection that fails to open the file is
    # reported by the shell before the command runs at all — which is how a
    # library documented as silent printed "brain-run-source.sh: line 34:
    # /data/run-sources.jsonl: Permission denied" into the add-on log on
    # every pass. Redirecting the group covers the shell's own message too.
    { printf '{"id":"%s","source":"%s","ts":%s%s}\n' \
        "$sid" "$source" "$(date +%s)" "$asked" >> "$BRAIN_RUN_SOURCES"; } 2>/dev/null || return 0
    _brain_prune_sources
    return 0
}

# Name a conversation by what a person said to open it (Morph's Ask line
# and Tell carry it as `person_words`), so the Chats rail titles it by
# their words and never by the prompt the caller wrapped round them. A
# line with a `title` and no `source`: run_sources.titles reads it.
brain_title_session() {
    local sid="$1" title="$2"
    [ -n "$sid" ] && [ -n "$title" ] || return 0
    command -v jq > /dev/null 2>&1 || return 0
    { jq -nc --arg id "$sid" --arg t "$title" --argjson ts "$(date +%s)" \
        '{id: $id, title: ($t | gsub("\\s+"; " ") | ltrimstr(" ") | rtrimstr(" ") | .[0:120]), ts: $ts}' \
        >> "$BRAIN_RUN_SOURCES"; } 2>/dev/null || return 0
    return 0
}

# Mint one and claim it. Prints the id, or nothing when the kernel's uuid
# source isn't readable — callers treat "" as "run without --session-id".
brain_new_session() {
    local sid
    sid=$(cat /proc/sys/kernel/random/uuid 2>/dev/null || true)
    [ -n "$sid" ] || return 0
    brain_claim_session "$sid" "$1"
    printf '%s' "$sid"
}

# An index, not a queue: capped rather than drained. Matched to
# run_sources.MAX_ENTRIES / PRUNE_SLACK so both halves let it drift equally.
_brain_prune_sources() {
    local lines
    lines=$(wc -l < "$BRAIN_RUN_SOURCES" 2>/dev/null || echo 0)
    [ "$lines" -gt 5000 ] 2>/dev/null || return 0
    # `cat > file`, never `mv`: mv swaps the inode, so a root caller's
    # prune re-created the ledger root-owned 0644 and the claude-side
    # writers (consolidator, study watcher) silently lost their claims
    # until the next restart re-chowned it — the same regression CLAUDE.md
    # records for the Python half's old prune. Truncating in place keeps
    # the owner and mode run.sh set. The unlocked overwrite can race a
    # concurrent append, same as the append path already accepts: a torn
    # line costs one claim, and every reader skips lines it cannot parse.
    { tail -n 4000 "$BRAIN_RUN_SOURCES" > "${BRAIN_RUN_SOURCES}.tmp"; } 2>/dev/null \
        && { cat "${BRAIN_RUN_SOURCES}.tmp" > "$BRAIN_RUN_SOURCES"; } 2>/dev/null
    rm -f "${BRAIN_RUN_SOURCES}.tmp" 2>/dev/null
    return 0
}

# Record one finished run in the panel's run journal — the shell half of
# panel/journal.py's `record`, and the only route by which a run started
# from a shell is counted, files a problem report when it fails, reaches the
# usage breakdown, and nudges the usage reading:
#
#   brain_journal_record SOURCE EXIT [--stderr FILE] [--envelope FILE] \
#       [--run-id ID] [--model M] [--duration S] [--error TEXT] [--extra k=v]
#
# Silent and always 0, this library's rule: bookkeeping about a run must
# never be the reason a pass reports a failure.
brain_journal_record() {
    local source="$1" code="${2:-0}" panel="${BRAIN_PANEL_DIR:-/opt/panel}"
    [ -n "$source" ] || return 0
    shift 2 2>/dev/null || shift $#
    [ -r "$panel/journal.py" ] || return 0
    command -v python3 > /dev/null 2>&1 || return 0
    { python3 "$panel/journal.py" record --source "$source" --exit "$code" "$@"; } \
        > /dev/null 2>&1 || true
    return 0
}
