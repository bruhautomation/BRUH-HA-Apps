#!/usr/bin/with-contenv bashio

# Assist Integration Listener
# Bridges Home Assistant conversation agent to Claude Code
#
# Communication with the HA custom integration uses a shared file directory:
#   /config/.brain/requests/   - incoming conversation requests (JSON)
#   /config/.brain/responses/  - outgoing conversation responses (JSON)
#   /config/.brain/sessions/   - conversation_id -> Claude session uuid
#
# Request format:  {"id": "<request-uuid>", "conversation_id": "<conv-id>",
#                   "text": "...", "type": "conversation", "ts": <epoch>,
#                   "timeout": <secs>, "system_prompt": "optional",
#                   "model": "optional", "conversation_history": [...]}
# Response format: {"id": "<request-uuid>", "text": "claude response"}
#
# The response file is named after the request "id", which the integration
# generates uniquely per request. Older integrations used the conversation
# id for both — the listener stays compatible because it always names the
# response after whatever "id" the request carried.
#
# Conversation continuity:
#   First turn of a conversation starts a Claude session with a generated
#   --session-id; the mapping conversation_id -> session uuid is stored in
#   sessions/. Follow-up turns use --resume so Claude keeps full context
#   server-side (faster: no history replay, prompt cache stays warm). If
#   resume fails — or the CLI predates the session flags — the listener
#   falls back to a fresh invocation with the replayed history the
#   integration includes in every request.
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
# Order is load-bearing: see the same block in automation-listener.sh. A
# `${BRAIN_x:-default}` above the source keeps the fallback forever, because
# the value arrives afterwards under its own name and the alias is never read
# again — which pinned assist_max_turns to 5 whatever the option said.
if [ -r /data/.brain_env ]; then
    # shellcheck disable=SC1091
    source /data/.brain_env
fi

# Which door a Claude run came through, for the MCP server every turn
# launches (it inherits this environment): the pool sets the same word on
# its workers, so the two voice implementations cannot answer it twice.
export BRAIN_CHANNEL=voice
unset BRAIN_CONVERSATIONS BRAIN_CONVERSATIONS_KEY

SUPERVISOR_TOKEN="${SUPERVISOR_TOKEN:-}"
SHARED_DIR="/config/.brain"
REQUESTS_DIR="$SHARED_DIR/requests"
RESPONSES_DIR="$SHARED_DIR/responses"
SESSIONS_DIR="$SHARED_DIR/sessions"
CACHE_DIR="$SHARED_DIR/cache"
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

# Touched when the installed Claude CLI doesn't support --session-id/--resume;
# the listener then sticks to legacy stateless invocations with history replay.
SESSION_FLAGS_MARKER="$CACHE_DIR/session_flags_unsupported"

# Cached area -> controllable entities map, spliced into the system prompt so
# Claude can act on "turn off the kitchen lights" without a get_areas
# round-trip (saves a whole model turn on most voice commands).
AREA_MAP_FILE="$CACHE_DIR/area_map.txt"
# The unfiltered map, for an agent whose own access level is the whole house
# (the integration's per-agent `access`) on an add-on gated to exposed.
AREA_MAP_FULL_FILE="$CACHE_DIR/area_map_full.txt"
AREA_MAP_TTL=300        # seconds before a background refresh is triggered
# How long the exposed map goes on being used after it was last filtered,
# while Home Assistant's exposure settings cannot be read. The pool's
# EXPOSED_MAP_KEEP.
EXPOSED_MAP_KEEP=1800
AREA_MAP_MAX_BYTES=16000

# The runaway guard on one request — not a budget, and not an add-on option:
# the request's own timeout is what bounds a voice answer, and a cap tight
# enough to matter truncated real commands. BRAIN_ASSIST_MAX_TURNS is an
# override for somebody who sets it by hand. A run that trips it is landed
# (brain-landing.sh) rather than reported as a failure.
MAX_TURNS="${BRAIN_ASSIST_MAX_TURNS:-40}"

# Default process-level timeout for claude -p commands (seconds), used when a
# request doesn't carry its own timeout. Must be shorter than the
# integration's bridge timeout (default 120s) so the listener always has time
# to write an error response file before the bridge gives up polling.
CLAUDE_TIMEOUT="${BRAIN_ASSIST_TIMEOUT:-105}"

# Subtracted from a request's bridge timeout to get the claude process limit,
# leaving room to classify errors and write the response file.
TIMEOUT_MARGIN=15
# How long before the integration gives up a person is answered at the latest.
ANSWER_MARGIN=3

# A request that can be answered later (the pool's `Pool.answer`, and its
# reasons): after this many seconds the person is told so, sooner at a
# satellite than in a dialog, and the same run goes on up to LATER_LIMIT.
ACK_AFTER="${BRAIN_ASSIST_ACK_AFTER:-20}"
ACK_AFTER_DIALOG="${BRAIN_ASSIST_ACK_AFTER_DIALOG:-45}"
LATER_LIMIT="${BRAIN_ASSIST_LATER_LIMIT:-600}"
LATER_MAX=2
# One folder per request being worked on after its promise.
LATER_DIR="$CACHE_DIR/voice-later"

mkdir -p "$REQUESTS_DIR" "$RESPONSES_DIR" "$SESSIONS_DIR" "$CACHE_DIR" "$LOG_DIR" "$LATER_DIR"

# Voice already mints its own session ids (that is how a follow-up turn
# resumes the same conversation), so labelling one costs a single call.
if [ -r /opt/scripts/brain-run-source.sh ]; then
    # shellcheck disable=SC1091
    source /opt/scripts/brain-run-source.sh
fi
# A run that ends on the turn cap is landed on its own session rather than
# answered with an error (see the library for why). Optional, like the
# ledger above: without it a tripped cap is what it was before.
if [ -r /opt/scripts/brain-landing.sh ]; then
    # shellcheck disable=SC1091
    source /opt/scripts/brain-landing.sh
fi

# Resolve the claude binary.  The wrapper at /usr/local/bin/claude-run
# drops to the non-root 'claude' user via su-exec so that Claude Code runs
# as UID 1000 inside the container.  If the wrapper doesn't exist yet, fall
# back to calling the native binary through su-exec directly.
CLAUDE_BIN="claude-run"
if [ ! -x /usr/local/bin/claude-run ]; then
    if [ "$(id -u)" = "0" ] && command -v su-exec >/dev/null 2>&1; then
        CLAUDE_BIN="su-exec claude /root/.local/bin/claude"
    fi
fi

# Two optional flags, asked of the installed CLI once (the pool's
# `cli_supports`, in shell): `--effort` for the plan's voice depth, and
# `--system-prompt-snapshot off` so a RESUMED conversation is answered
# under this request's system prompt rather than the one its first turn
# recorded — yesterday's area map, an agent profile since changed. A flag
# the CLI does not list is not sent: an unknown one ends the run unspoken.
CLI_HELP=$(${CLAUDE_BIN} --help < /dev/null 2>&1 || true)
CLI_HAS_EFFORT=0
CLI_HAS_SNAPSHOT=0
CLI_HAS_SETTING_SOURCES=0
case "$CLI_HELP" in *--effort*) CLI_HAS_EFFORT=1 ;; esac
case "$CLI_HELP" in *--system-prompt-snapshot*) CLI_HAS_SNAPSHOT=1 ;; esac
case "$CLI_HELP" in *--setting-sources*) CLI_HAS_SETTING_SOURCES=1 ;; esac
unset CLI_HELP

# A voice run starts in /config, and a `-p` run there reads the project's
# CLAUDE.md even with --system-prompt: the terminal's 25–40 KB guide, which
# also tells it to confirm before acting. No setting sources drops it; the
# Home Assistant server is then named explicitly, and the voice settings
# still arrive through --settings or claude-run's headless settings. The
# pool's `isolation_args`, in shell.
isolation_args() {
    if [ "$CLI_HAS_SETTING_SOURCES" = "1" ] && [ -f /config/.mcp.json ]; then
        printf '%s\n' --setting-sources "" --mcp-config /config/.mcp.json --strict-mcp-config
    fi
}

# What a person does about a credential that will not work: the panel's
# own button, never `/login` in a terminal `enable_terminal` can remove.
AUTH_REMEDY="Open brAIn from the sidebar and press Settings, then Account, then Sign in again — Assist picks up the fresh sign-in automatically."

bashio::log.info "Assist listener starting (UID=$(id -u), claude=$CLAUDE_BIN, max_turns=$MAX_TURNS, default_timeout=${CLAUDE_TIMEOUT}s)..."
bashio::log.info "Watching $REQUESTS_DIR for conversation requests"
bashio::log.info "Debug logs: $LOG_DIR/assist-*.log"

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
# Runs at startup and after an /api/mcp error is detected — NOT per request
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

    # Check Claude Code's project-level configs for /api/mcp entries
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

# ---------------------------------------------------------------------------
# Area map (cached) — lets Claude skip the get_areas round-trip
# ---------------------------------------------------------------------------

# A scratch file beside $1 that no other writer can be handed, readable the
# way the map always was (mktemp makes it 0600, and the pool and the panel
# read these). Prints its path; fails when one cannot be made.
area_map_scratch() {
    local tmp
    tmp=$(mktemp "${1}.XXXXXX") || return 1
    chmod 644 "$tmp" 2>/dev/null || true
    printf '%s' "$tmp"
}

refresh_area_map() {
    [ -n "$SUPERVISOR_TOKEN" ] || return 1

    # Pure core-Jinja (namespace + split) — no HA-version-specific tests like
    # `match`/`regex_match`, so it renders on any HA release. Weather and
    # person entities usually have no area, so they get their own sections —
    # FIRST, so a truncated oversized map can only ever drop areas, never
    # the sections voice asks about constantly.
    local template payload rendered
    template=$(cat << 'JINJA'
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
JINJA
)
    payload=$(jq -n --arg t "$template" '{"template": $t}')
    rendered=$(curl -s -m 10 -X POST \
        -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" \
        -H "Content-Type: application/json" \
        -d "$payload" \
        "http://supervisor/core/api/template" 2>/dev/null) || rendered=""

    # Error responses come back as JSON ({"message": ...}); a good render is
    # plain "Area: entity, entity" lines.
    case "$rendered" in
        "{"*|"")
            echo "[$(date '+%Y-%m-%d %H:%M:%S')] AREA-MAP refresh FAILED: ${rendered:0:300}" \
                >> "$(today_log assist)"
            return 1
            ;;
    esac
    echo "$rendered" | grep -q ":" || {
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] AREA-MAP refresh produced no entries" \
            >> "$(today_log assist)"
        return 1
    }

    # The whole-house copy first, before anything is filtered out of it.
    # Every write goes through a scratch name only this call holds
    # (`area_map_scratch`): two refreshes at once used to share one
    # `<file>.tmp`, and the second `mv` found it already moved.
    local full_tmp
    if full_tmp=$(area_map_scratch "$AREA_MAP_FULL_FILE"); then
        printf '%s\n' "$rendered" | head -c "$AREA_MAP_MAX_BYTES" > "$full_tmp" \
            && mv -f "$full_tmp" "$AREA_MAP_FULL_FILE" || rm -f "$full_tmp"
    fi

    # What voice may see: the map is filtered to what Home Assistant
    # exposes to Assist, through the one module the worker pool and the MCP
    # server read. While the exposure cannot be read, the map filtered last
    # goes on as it is for EXPOSED_MAP_KEEP, and past that the map is EMPTIED
    # — fail closed, with the reason in the log either way. An agent set to
    # Whole house or Full admin reads the unfiltered copy written above.
    local filtered last_filtered emptied=""
    if filtered=$(printf '%s\n' "$rendered" | python3 \
            "${BRAIN_SCRIPTS_DIR:-/opt/scripts}/brain_exposed.py" filter \
            "$CACHE_DIR/exposed_entities.json" \
            2>> "$(today_log assist)"); then
        rendered="$filtered"
    else
        last_filtered=$(stat -c %Y "$AREA_MAP_FILE" 2>/dev/null || echo 0)
        if [ $(( $(date +%s) - last_filtered )) -le "$EXPOSED_MAP_KEEP" ]; then
            echo "[$(date '+%Y-%m-%d %H:%M:%S')] AREA-MAP kept as it was: Home Assistant's exposure settings could not be read (an agent set to Whole house is not gated)" \
                >> "$(today_log assist)"
            return 0
        fi
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] AREA-MAP emptied: Home Assistant's exposure settings could not be read (an agent set to Whole house is not gated)" \
            >> "$(today_log assist)"
        rendered=""
        emptied=1
    fi

    # Truncate oversized maps on a line boundary (a cut-off entity_id would
    # be worse than a missing area) and make the truncation visible.
    local map_tmp
    map_tmp=$(area_map_scratch "$AREA_MAP_FILE") || return 1
    if [ "${#rendered}" -gt "$AREA_MAP_MAX_BYTES" ]; then
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] AREA-MAP truncated: ${#rendered} chars > ${AREA_MAP_MAX_BYTES} (some areas omitted — raise AREA_MAP_MAX_BYTES if entities are missed)" \
            >> "$(today_log assist)"
        printf '%s\n' "$rendered" | head -c "$AREA_MAP_MAX_BYTES" | sed '$d' > "$map_tmp"
        # Said in the prompt, not only in the log: a map that claims to be
        # complete tells the model not to search for the room it cannot see.
        printf '1' > "$CACHE_DIR/area_map.cut" 2>/dev/null || true
    else
        printf '%s\n' "$rendered" > "$map_tmp"
        rm -f "$CACHE_DIR/area_map.cut"
    fi
    mv -f "$map_tmp" "$AREA_MAP_FILE" || { rm -f "$map_tmp"; return 1; }
    # An empty map is asked for again at the next request.
    [ -z "$emptied" ] || touch -d @0 "$AREA_MAP_FILE" 2>/dev/null || true
    return 0
}

# Prints the cached map (possibly empty). Stale-while-revalidate: an old
# cache is served immediately and refreshed in the background.
get_area_map() {
    if [ -f "$AREA_MAP_FILE" ]; then
        local now mtime age
        now=$(date +%s)
        mtime=$(stat -c %Y "$AREA_MAP_FILE" 2>/dev/null || echo 0)
        age=$((now - mtime))
        if [ "$age" -gt "$AREA_MAP_TTL" ]; then
            (refresh_area_map >/dev/null 2>&1 || true) &
        fi
    else
        # First request pays the one-time render (~100-300ms)
        refresh_area_map >/dev/null 2>&1 || true
    fi
    # An agent that chose the whole house reads the unfiltered copy; every
    # other agent reads the exposed map.
    if [ "${AGENT_EXPOSED:-}" = "0" ] \
            && [ -f "$AREA_MAP_FULL_FILE" ]; then
        cat "$AREA_MAP_FULL_FILE" 2>/dev/null || true
        return
    fi
    cat "$AREA_MAP_FILE" 2>/dev/null || true
}

# The integration's per-agent `access`, read off the request into two
# switches — the same two the worker pool's ACCESS_LEVELS holds, and the
# same words (`voice`, `house`, `admin`). `addon` — what an agent made
# before 2.9 carries — and no field at all are `voice`: the add-on-wide
# options they used to follow are gone. A word this does not know is
# `voice` too, the narrowest, because a typo must never widen what a
# speaker can do.
# protected_entities is enforced in the MCP server and no level lifts it.
resolve_agent_access() {
    AGENT_ACCESS="${1:-voice}"
    case "$AGENT_ACCESS" in
        voice) AGENT_MCP_ONLY=1; AGENT_EXPOSED=1 ;;
        house) AGENT_MCP_ONLY=1; AGENT_EXPOSED=0 ;;
        admin) AGENT_MCP_ONLY=0; AGENT_EXPOSED=0 ;;
        *) AGENT_ACCESS=voice; AGENT_MCP_ONLY=1; AGENT_EXPOSED=1 ;;
    esac
}

# The names the household says (brain_voice_names.py), as the JSON the prompt
# builder takes. Served as they are and gathered again behind the turn once
# they are old, like the map.
get_names() {
    local names_py="${BRAIN_SCRIPTS_DIR:-/opt/scripts}/brain_voice_names.py"
    local names status=0
    names=$(python3 "$names_py" show 2>> "$(today_log assist)") || status=$?
    if [ "$status" = "3" ]; then
        (python3 "$names_py" refresh > /dev/null 2>> "$(today_log assist)" || true) &
    fi
    printf '%s' "${names:-{\}}"
}

# ---------------------------------------------------------------------------
# Local time (HA's timezone, cached by run.sh)
# ---------------------------------------------------------------------------

HA_TZ_FILE="$CACHE_DIR/ha_timezone"

# One-line local-time stamp for each message; empty when no tz is known.
local_time_line() {
    local tz=""
    [ -r "$HA_TZ_FILE" ] && tz=$(cat "$HA_TZ_FILE")
    [ -n "$tz" ] || return 0
    TZ="$tz" date "+(Local time: %A %Y-%m-%d %H:%M $tz)"
}

# ---------------------------------------------------------------------------
# Housekeeping
# ---------------------------------------------------------------------------

# Orphaned files no longer poison conversations (request/response names are
# unique per request), but they still accumulate — sweep them periodically.
cleanup_stale_files() {
    find "$RESPONSES_DIR" -name '*.json' -mmin +30 -delete 2>/dev/null || true
    find "$RESPONSES_DIR" -name '*.tmp' -mmin +30 -delete 2>/dev/null || true
    find "$REQUESTS_DIR" -name '*.work.*' -mmin +30 -delete 2>/dev/null || true
    # Session mappings older than 7 days — Claude Code's own session cleanup
    # will have removed the underlying session by then anyway.
    find "$SESSIONS_DIR" -type f -mmin +10080 -delete 2>/dev/null || true
    # Left by a request that died with its listener: LATER_LIMIT is long past.
    find "$LATER_DIR" -mindepth 1 -type d -mmin +15 -delete 2>/dev/null || true
    # Debug logs hold full voice transcripts: age them out (default 7 days,
    # BRAIN_LOG_RETENTION_DAYS overrides) and keep them owner-only — they
    # live under /config and would otherwise ride into every HA full backup.
    local retention_days="${BRAIN_LOG_RETENTION_DAYS:-7}"
    find "$LOG_DIR" -name '*.log' -mtime "+${retention_days}" -delete 2>/dev/null || true
    chmod 700 "$LOG_DIR" 2>/dev/null || true
    chmod 600 "$LOG_DIR"/*.log 2>/dev/null || true
}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# Format conversation history from JSON array into a readable transcript
format_history() {
    local history_json="$1"
    if [ -z "$history_json" ] || [ "$history_json" = "null" ] || [ "$history_json" = "[]" ]; then
        echo ""
        return
    fi
    # Convert each entry to "Role: content" format
    echo "$history_json" | jq -r '.[] | "\(.role | ascii_upcase): \(.content)"' 2>/dev/null || echo ""
}

# Log debug information for a request
log_request_debug() {
    local req_id="$1"
    local text="$2"
    local model="$3"
    local prompt_chars="$4"
    local session_mode="$5"
    local area_map_chars="$6"
    local log_file="$(today_log assist)"

    {
        echo "================================================================"
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] REQUEST $req_id"
        echo "  Channel:  conversation_agent"
        echo "  Text:     $text"
        echo "  Model:    ${model:-default}"
        echo "  Session:  ${session_mode}"
        echo "  Prompt:   $prompt_chars chars"
        echo "  AreaMap:  ${area_map_chars:-0} chars"
        echo "  MaxTurns: $MAX_TURNS"
        echo "  Access:   ${AGENT_ACCESS:-voice}"
    } >> "$log_file"
}

# Log debug information for a response
log_response_debug() {
    local req_id="$1"
    local response="$2"
    local duration="$3"
    local stderr_output="$4"
    local log_file="$(today_log assist)"

    local response_chars=${#response}
    local response_lines
    response_lines=$(echo "$response" | wc -l)

    # Extract token/cost info from stderr if available (Claude Code outputs stats to stderr)
    local token_info=""
    if [ -n "$stderr_output" ]; then
        token_info=$(echo "$stderr_output" | grep -iE 'token|cost|usage|input|output' | head -5) || true
    fi

    {
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] RESPONSE $req_id"
        echo "  Duration:  ${duration}s"
        echo "  Response:  $response_chars chars, $response_lines lines"
        if [ -n "$token_info" ]; then
            echo "  Tokens:    $token_info"
        fi
        echo "  Preview:   ${response:0:200}"
        if [ -n "$stderr_output" ]; then
            echo "  Stderr:    ${stderr_output:0:500}"
        fi
        echo "----------------------------------------------------------------"
    } >> "$log_file"
}

# Run claude -p once. Uses the caller's locals (bash dynamic scoping):
#   output_file, stderr_file, steps_file, final_system_prompt, model_flag
# Args: $1=process timeout (s), $2=session spec ("resume:<id>", "new:<id>",
#       or "" for legacy stateless), $3=user message
# "1" while voice is gated to what Home Assistant exposes to Assist; the MCP
# server launched for the turn reads it (BRAIN_EXPOSED_ONLY) and refuses to
# read or act on anything else.
exposed_only_flag() {
    [ -n "${AGENT_EXPOSED:-}" ] || resolve_agent_access voice
    echo "$AGENT_EXPOSED"
}

# "1" while this agent's Bash/file/web deny-list applies.
mcp_only_flag() {
    [ -n "${AGENT_MCP_ONLY:-}" ] || resolve_agent_access voice
    echo "$AGENT_MCP_ONLY"
}

# What a run did, read off its events: brain_voice_steps.py, which the pool
# imports. Args: $1=verb, then that verb's own.
voice_steps() {
    python3 "${BRAIN_SCRIPTS_DIR:-/opt/scripts}/brain_voice_steps.py" "$@"
}

# A run prints the stream of its events, which says what it did even when it
# stops before its answer. This leaves in its place the words it closed with
# ("" for a run that closed with no reply), and adds its tool calls to
# $steps_file. Args: $1=the file, $2=the CLI's exit status. Returns that
# status, or 1 for a run the CLI ended as an error with a status of 0.
read_events() {
    local how=0
    voice_steps read "$1" "$steps_file" 2>>"$stderr_file" || how=$?
    # Events nobody could read are not an answer.
    case "$how" in 0|3) ;; *) : > "$1" ;; esac
    [ "$2" = "0" ] && [ "$how" = "3" ] && return 1
    return "$2"
}

invoke_claude() {
    local limit="$1" session_spec="$2" message="$3" status=0
    local session_args=()
    case "$session_spec" in
        resume:*)
            session_args=(--resume "${session_spec#resume:}")
            [ "$CLI_HAS_SNAPSHOT" = "1" ] && session_args+=(--system-prompt-snapshot off)
            ;;
        new:*)    session_args=(--session-id "${session_spec#new:}") ;;
    esac

    # Voice tool scoping (the agent's level, mcp_only) — deny-list settings
    local scope_args=()
    if [ "$(mcp_only_flag)" = "1" ] && [ -f "$SHARED_DIR/assist_settings.json" ]; then
        scope_args=(--settings "$SHARED_DIR/assist_settings.json")
    fi

    # Run Claude in print mode from /config so it finds .mcp.json for HA tools
    # and .claude/settings.local.json for pre-approved tool permissions.
    # BRAIN_DENIED_SERVICES is inherited by the MCP server subprocess and
    # enforced in call_service (covers every control_* tool).
    local iso_args=()
    mapfile -t iso_args < <(isolation_args)
    # shellcheck disable=SC2086
    (cd /config && printf '%s' "$message" | BRAIN_DENIED_SERVICES="${DENIED_SERVICES_CSV:-}" \
        BRAIN_EXPOSED_ONLY="$(exposed_only_flag)" timeout "$limit" \
        ${CLAUDE_BIN} -p --verbose --output-format stream-json --max-turns "$MAX_TURNS" \
        --system-prompt "$final_system_prompt" \
        "${iso_args[@]}" "${session_args[@]}" "${scope_args[@]}" \
        ${model_flag} ${effort_flag} > "$output_file" 2>"$stderr_file") || status=$?
    read_events "$output_file" "$status"
}

# The landing for a request that ended on the turn cap: the same command
# as invoke_claude, resumed on the session it ran under, through the one
# shared implementation in brain-landing.sh. Overwrites $output_file and
# $stderr_file, exactly as invoke_claude does.
# Args: $1=session id to resume, $2=seconds left on the request's budget
land_claude() {
    local sid="$1" limit="$2" status=0
    local scope_args=()
    if [ "$(mcp_only_flag)" = "1" ] && [ -f "$SHARED_DIR/assist_settings.json" ]; then
        scope_args=(--settings "$SHARED_DIR/assist_settings.json")
    fi
    # The landing is a resume too, so it is answered under this request's
    # system prompt for invoke_claude's reason.
    [ "$CLI_HAS_SNAPSHOT" = "1" ] && scope_args+=(--system-prompt-snapshot off)
    local iso_args=()
    mapfile -t iso_args < <(isolation_args)
    scope_args+=("${iso_args[@]}")
    # Into a scratch file, moved over only on success: a landing refused
    # for want of time or a session must not take the run's own output
    # with it.
    # shellcheck disable=SC2086
    (cd /config && BRAIN_DENIED_SERVICES="${DENIED_SERVICES_CSV:-}" \
        BRAIN_EXPOSED_ONLY="$(exposed_only_flag)" \
        brain_land "$sid" "$limit" "$stderr_file" -- \
        ${CLAUDE_BIN} -p --verbose --output-format stream-json \
        --system-prompt "$final_system_prompt" \
        "${scope_args[@]}" ${model_flag} ${effort_flag} > "${output_file}.land") || status=$?
    # Read where it failed too, for what it did before that.
    if [ -s "${output_file}.land" ] && read_events "${output_file}.land" "$status"; then
        mv -f "${output_file}.land" "$output_file"
        return 0
    fi
    rm -f "${output_file}.land"
    return 1
}

# Write one request's answer (atomic via tmp + rename). A failure carries its
# word beside the sentence so the integration can answer it as an error
# rather than speak it as a reply; an answer is the file it always was. The
# words go to jq as a file (one argument holds 128 KB), and only an answer
# written whole is moved into place.
# Args: $1=request id, $2=text, $3=the failure's word, or ""
write_response() {
    local resp_file="$RESPONSES_DIR/${1}.json"
    local tmp_file="${resp_file}.tmp" text_file=""
    if ! { text_file=$(mktemp) && printf '%s' "$2" > "$text_file" \
            && jq -n --arg id "$1" --rawfile text "$text_file" --arg error "$3" \
                '{"id": $id, "text": $text} + (if $error == "" then {} else {"error": $error} end)' > "$tmp_file" \
            && [ -s "$tmp_file" ]; }; then
        bashio::log.error "The answer for [$1] (${#2} chars) could not be written; a failure was delivered instead"
        printf '{"id": "%s", "text": "%s", "error": "%s"}\n' \
            "$(printf '%s' "$1" | tr -d '"\\\000-\037')" \
            "brAIn had an answer but could not save it. Check the brAIn add-on logs." \
            "${3:-error}" > "$tmp_file" || true
    fi
    rm -f ${text_file:+"$text_file"}
    mv "$tmp_file" "$resp_file"
}

# What the conversation's next turn has to know, and an answer that comes
# after its promise: brain_voice_later.py, which the pool imports.
# Args: $1=verb, $2=the conversation's file; a JSON object on stdin.
voice_later() {
    python3 "${BRAIN_SCRIPTS_DIR:-/opt/scripts}/brain_voice_later.py" "$@"
}

# Whether this request has called a tool, in any of its runs so far.
begun() {
    jq -e '(.calls | length) > 0' "$steps_file" > /dev/null 2>&1
}

# Whether none of those runs did anything that may have changed something. A
# command counts as something that may have, and so does not being able to tell.
unchanged() {
    voice_steps unchanged "$steps_file" 2>/dev/null
}

# Process a conversation request file
process_request() {
    local req_file="$1"

    # Claim the request atomically so the startup-backlog scan, inotify
    # events, and the polling fallback can never double-process one file.
    # The .work.<pid> name doesn't match the *.json watch patterns.
    local work_file="${req_file%.json}.work.${BASHPID:-$$}"
    mv "$req_file" "$work_file" 2>/dev/null || return 0

    local req_id text system_prompt history_json model conv_id req_ts req_timeout
    local context_json

    req_id=$(jq -r '.id // empty' "$work_file" 2>/dev/null)
    text=$(jq -r '.text // empty' "$work_file" 2>/dev/null)
    system_prompt=$(jq -r '.system_prompt // empty' "$work_file" 2>/dev/null)
    history_json=$(jq -c '.conversation_history // []' "$work_file" 2>/dev/null)
    model=$(jq -r '.model // empty' "$work_file" 2>/dev/null)
    # Words of the command line below (`brain.send_prompt` takes one from any
    # signed-in user), so only a model's name is a model.
    case "$model" in
        -*|*[!A-Za-z0-9._:/@\[\]-]*) model="" ;;
    esac
    # Per-agent service deny-list -> exported to the MCP server (see
    # invoke_claude). Comma-joined "domain.service" / "domain.*" patterns.
    DENIED_SERVICES_CSV=$(jq -r '(.denied_services // []) | join(",")' "$work_file" 2>/dev/null)
    resolve_agent_access "$(jq -r '.access // "voice"' "$work_file" 2>/dev/null | tr -cd 'a-z')"
    # Older integrations used the conversation id as the request id
    conv_id=$(jq -r '.conversation_id // .id // empty' "$work_file" 2>/dev/null | tr -cd 'A-Za-z0-9_-')
    req_ts=$(jq -r '.ts // empty' "$work_file" 2>/dev/null)
    req_timeout=$(jq -r '.timeout // empty' "$work_file" 2>/dev/null)
    # Where the request came from and who asked (the integration resolves
    # the satellite to a room and the user to a person). Read now, while
    # the file exists; turned into words below, in the TURN.
    context_json=$(jq -c 'if (.context | type) == "object" then .context else {} end' "$work_file" 2>/dev/null)
    # Who called (the integration's `asked_by`), kept with the session's claim.
    local asked_by
    asked_by=$(jq -r '.context.asked_by? // empty' "$work_file" 2>/dev/null)
    # Whether a person is waiting who can be told afterwards, and at which
    # satellite (the integration's `answer_later`).
    local later satellite
    later=$(jq -r 'if (.later | type) == "object" then "1" else "0" end' "$work_file" 2>/dev/null)
    # Still true where there is no place for a promise.
    local waiting="$later"
    satellite=$(jq -r '.later.satellite? // empty' "$work_file" 2>/dev/null)

    if [ -z "$req_id" ] || [ -z "$text" ]; then
        bashio::log.warning "Invalid request file: $req_file"
        rm -f "$work_file"
        return
    fi

    # Bridge wait window for this request (drives staleness + process limit)
    local has_req_timeout=1
    case "$req_timeout" in
        ''|*[!0-9]*) req_timeout=120; has_req_timeout=0 ;;
    esac
    case "$req_ts" in
        *[!0-9.]*) req_ts="" ;;
    esac

    # Discard requests nobody is waiting for anymore (add-on was stopped,
    # bridge already timed out). Answering them would waste a Claude run.
    local now age
    now=$(date +%s)
    if [ -n "$req_ts" ]; then
        age=$((now - ${req_ts%.*}))
    else
        age=$((now - $(stat -c %Y "$work_file" 2>/dev/null || echo "$now")))
    fi
    if [ "$age" -gt $((req_timeout + 10)) ] 2>/dev/null; then
        bashio::log.warning "Discarding stale request [$req_id] (${age}s old > ${req_timeout}s window)"
        rm -f "$work_file"
        return
    fi

    bashio::log.info "Assist request [$req_id]: $text"
    rm -f "$work_file"

    cleanup_stale_files

    # Cheap canonical-config check only — the deep cleanup runs at startup
    # and after detected /api/mcp errors, not on every request.
    verify_mcp_config_fast

    # Claude process limit: leave margin to classify errors and write the
    # response before the bridge stops polling. Requests without a timeout
    # (older integration) keep the configured default.
    local claude_limit
    if [ "$has_req_timeout" = "1" ]; then
        claude_limit=$((req_timeout - TIMEOUT_MARGIN))
        [ "$claude_limit" -lt 30 ] && claude_limit=30
    else
        claude_limit="$CLAUDE_TIMEOUT"
    fi
    # A person is answered while the integration still listens, which a short
    # timeout option ends before the least time a run is given.
    if [ "$waiting" = "1" ] && [ "$claude_limit" -gt $((req_timeout - ANSWER_MARGIN)) ]; then
        claude_limit=$((req_timeout - ANSWER_MARGIN))
        [ "$claude_limit" -lt 1 ] && claude_limit=1
    fi
    # A place among the LATER_MAX that may be promised an answer: taken now,
    # given back when the run is over. Counting the promises already made let
    # several requests that came in together each find room.
    local place="" n
    if [ "$later" = "1" ]; then
        later=0
        for n in $(seq "$LATER_MAX"); do
            if mkdir "$LATER_DIR/place-$n" 2>/dev/null; then
                place="$LATER_DIR/place-$n"
                later=1
                break
            fi
        done
    fi
    local ack_after="$claude_limit"
    if [ "$later" = "1" ]; then
        local wait_for="$ACK_AFTER_DIALOG"
        [ -n "$satellite" ] && wait_for="$ACK_AFTER"
        [ "$wait_for" -lt "$ack_after" ] && ack_after="$wait_for"
        claude_limit="$LATER_LIMIT"
    fi

    # Build model flag (each conversation agent can specify its own model)
    # A conversation agent that names no model takes the plan's tier for
    # voice (`BRAIN_MODEL_VOICE`, off panel/model_plan.py via /data/.brain_env).
    local effort_flag=""
    if [ -z "$model" ] || [ "$model" = "default" ]; then
        model="${BRAIN_MODEL_VOICE:-}"
        # The plan's depth rides with the plan's model and only with it —
        # an agent that chose a model chose what it gets (engine's rule).
        if [ -n "$model" ] && [ -n "${BRAIN_EFFORT_VOICE:-}" ] && [ "$CLI_HAS_EFFORT" = "1" ]; then
            effort_flag="--effort ${BRAIN_EFFORT_VOICE}"
        fi
    fi
    local model_flag=""
    if [ -n "$model" ]; then
        model_flag="--model $model"
    fi

    # The voice system prompt comes from the one module the pool imports
    # (brain_voice_context.system_prompt): this listener used to carry a hand
    # copy that had drifted from the pool's (no remember_fact line, a byte
    # cut on memory, the blocks in a different order).
    local area_map capabilities memory_text="" tz="" partial=false
    area_map=$(get_area_map)
    [ -f "$CACHE_DIR/area_map.cut" ] && partial=true
    capabilities=$(python3 "${BRAIN_SCRIPTS_DIR:-/opt/scripts}/brain_exposed.py" \
            capabilities "$(exposed_only_flag)" "$(mcp_only_flag)" 2>/dev/null || true)
    if [ "${BRAIN_MEMORY_INJECTION:-true}" != "false" ]; then
        local memory_dir="${BRAIN_MEMORY_DIR:-/config/.brain/memory}"
        if [ -s "$memory_dir/voice.md" ]; then
            memory_text=$(cat "$memory_dir/voice.md" 2>/dev/null)
        elif [ -s "$memory_dir/memory.md" ]; then
            memory_text=$(cat "$memory_dir/memory.md" 2>/dev/null)
        fi
    fi
    [ -r "$HA_TZ_FILE" ] && tz=$(cat "$HA_TZ_FILE" 2>/dev/null)
    local base_system_prompt names
    names=$(get_names)
    if ! base_system_prompt=$(jq -n --arg custom "$system_prompt" --arg tz "$tz" \
            --arg area_map "$area_map" --arg memory "$memory_text" \
            --arg capabilities "$capabilities" --argjson partial "$partial" \
            --argjson names "$names" --arg model "$model" \
            '{custom: $custom, tz: $tz, area_map: $area_map, memory: $memory,
              memory_max: 2048, capabilities: $capabilities, partial: $partial,
              names: $names, model: $model}' \
            | python3 "${BRAIN_SCRIPTS_DIR:-/opt/scripts}/brain_voice_context.py" system-prompt) \
            || [ -z "$base_system_prompt" ]; then
        # The run is not the label: a prompt that could not be composed is
        # the shortest honest one, not a refused request.
        base_system_prompt="You are a helpful Home Assistant voice assistant. Replies are spoken aloud: answer in one or two short sentences."
    fi

    local final_system_prompt="$base_system_prompt"

    # Two message variants: resumed sessions already hold the prior turns
    # server-side, fresh sessions get the replayed transcript. Each carries
    # a local-time stamp so time questions need zero tool calls.
    local time_line
    time_line=$(local_time_line)
    # What the turns before this one left: the session to resume, and whether
    # one of them was stopped or is still being worked on.
    local session_file="" carried='{"session": "", "notes": [], "seen": []}'
    if [ -n "$conv_id" ]; then
        session_file="$SESSIONS_DIR/$conv_id"
        carried=$(voice_later begin "$session_file" 2>/dev/null) \
            || carried='{"session": "", "notes": [], "seen": []}'
    fi
    # The context block, from the one module that writes it (the pool
    # imports the same file), between the time stamp and the words.
    local context_block=""
    context_block=$(printf '%s' "$carried" \
        | jq -c --argjson context "${context_json:-{\}}" '{context: $context, notes: .notes}' \
        | python3 "${BRAIN_SCRIPTS_DIR:-/opt/scripts}/brain_voice_context.py" preamble 2>/dev/null || true)
    local stamped_text="$text"
    [ -n "$context_block" ] && stamped_text="${context_block}
${text}"
    [ -n "$time_line" ] && stamped_text="${time_line}
${stamped_text}"
    local message_resume="$stamped_text"
    local message_fresh="$stamped_text"
    local history_text
    history_text=$(format_history "$history_json")
    if [ -n "$history_text" ]; then
        message_fresh="Previous conversation:
${history_text}

USER: ${stamped_text}"
    fi

    # Resolve the Claude session for this conversation
    local resume_session="" new_session="" session_mode="legacy"
    if [ ! -f "$SESSION_FLAGS_MARKER" ]; then
        resume_session=$(printf '%s' "$carried" | jq -r '.session')
        if [ -n "$resume_session" ]; then
            session_mode="resume"
            command -v brain_claim_session > /dev/null 2>&1 \
                && brain_claim_session "$resume_session" voice "$asked_by"
        fi
        if [ -z "$resume_session" ]; then
            new_session=$(cat /proc/sys/kernel/random/uuid 2>/dev/null || true)
            if [ -n "$new_session" ]; then
                session_mode="new"
                # Claimed before the run, so a voice turn that then fails
                # still leaves a transcript the rail can attribute.
                command -v brain_claim_session > /dev/null 2>&1 \
                    && brain_claim_session "$new_session" voice "$asked_by"
            fi
        fi
    fi

    # Log the request for debugging
    log_request_debug "$req_id" "$text" "$model" "${#message_fresh}" "$session_mode" "${#area_map}"

    local output_file stderr_file steps_file
    output_file=$(mktemp)
    stderr_file=$(mktemp)
    steps_file=$(mktemp)

    local start_time
    start_time=$(date +%s)

    # The promise, if the run outlasts the wait. The folder is taken by
    # whichever comes first, the promise or the answer, so a request is
    # answered by exactly one of them.
    local promised="$LATER_DIR/$req_id" promise_pid=""
    if [ "$later" = "1" ]; then
        (
            sleep "$ack_after"
            mkdir "$promised" 2>/dev/null || exit 0
            if [ -n "$session_file" ]; then
                jq -n --arg job "$req_id" --arg asked "$text" '{job: $job, asked: $asked}' \
                    | voice_later hand-off "$session_file" || true
            fi
            write_response "$req_id" "$(python3 \
                "${BRAIN_SCRIPTS_DIR:-/opt/scripts}/brain_voice_context.py" later)" ""
        ) &
        promise_pid=$!
    fi

    local exit_code=0
    case "$session_mode" in
        resume) invoke_claude "$claude_limit" "resume:$resume_session" "$message_resume" || exit_code=$? ;;
        new)    invoke_claude "$claude_limit" "new:$new_session" "$message_fresh" || exit_code=$? ;;
        *)      invoke_claude "$claude_limit" "" "$message_fresh" || exit_code=$? ;;
    esac

    local response stderr_output
    response=$(cat "$output_file" 2>/dev/null || echo "")
    stderr_output=$(cat "$stderr_file" 2>/dev/null || echo "")

    # A run that ended on the turn cap is landed, not retried and not
    # reported: resumed on its own session with two turns and told to
    # answer with what it has. Checked BEFORE the empty-response recovery
    # below, which would otherwise read a tripped cap in resume mode as a
    # vanished session and start the whole conversation over. Legacy mode
    # has no session to resume, so it keeps the ending it had.
    if [ "$session_mode" != "legacy" ] \
        && command -v brain_hit_turn_cap > /dev/null 2>&1 \
        && brain_hit_turn_cap "$response" "$stderr_file"; then
        local land_sid="$resume_session" land_left
        [ "$session_mode" = "new" ] && land_sid="$new_session"
        land_left=$(( claude_limit - ( $(date +%s) - start_time ) ))
        bashio::log.info "Assist request [$req_id] ran out of room — landing it (${land_left}s left)"
        if land_claude "$land_sid" "$land_left"; then
            exit_code=0
            response=$(cat "$output_file" 2>/dev/null || echo "")
            stderr_output=$(cat "$stderr_file" 2>/dev/null || echo "")
        fi
    fi

    # Recovery: one retry within the remaining time budget when the first
    # attempt produced nothing, unless it may have changed something: a toggle
    # or a notification that went out once must not go out twice.
    if [ -z "$response" ] && unchanged; then
        local elapsed remaining
        elapsed=$(( $(date +%s) - start_time ))
        remaining=$(( claude_limit - elapsed ))

        if echo "$stderr_output" | grep -qi "unknown option\|unrecognized option"; then
            # CLI predates --session-id/--resume: remember and go legacy
            bashio::log.warning "Claude CLI lacks session flags — falling back to stateless mode permanently"
            touch "$SESSION_FLAGS_MARKER"
            session_mode="legacy"
            new_session=""
            if [ "$remaining" -ge 20 ]; then
                exit_code=0
                invoke_claude "$remaining" "" "$message_fresh" || exit_code=$?
                response=$(cat "$output_file" 2>/dev/null || echo "")
                stderr_output=$(cat "$stderr_file" 2>/dev/null || echo "")
            fi
        elif [ "$session_mode" = "resume" ] && [ "$remaining" -ge 20 ]; then
            # Stored session is gone (cleanup, CLI update) — start fresh.
            # The conversation's file is left: `end` below puts the new
            # session in it, and a promise may have handed it on already.
            bashio::log.warning "Resume of session failed for [$req_id] — retrying with a fresh session"
            resume_session=""
            new_session=$(cat /proc/sys/kernel/random/uuid 2>/dev/null || true)
            exit_code=0
            command -v brain_claim_session > /dev/null 2>&1 \
                && brain_claim_session "$new_session" voice "$asked_by"
            if [ -n "$new_session" ]; then
                session_mode="new"
                invoke_claude "$remaining" "new:$new_session" "$message_fresh" || exit_code=$?
            else
                session_mode="legacy"
                invoke_claude "$remaining" "" "$message_fresh" || exit_code=$?
            fi
            response=$(cat "$output_file" 2>/dev/null || echo "")
            stderr_output=$(cat "$stderr_file" 2>/dev/null || echo "")
        fi
    fi

    local end_time duration
    end_time=$(date +%s)
    duration=$((end_time - start_time))
    # A run that closed without an error and without closing words, most often
    # one that did what it was asked. What that is worth is the pool's rule too
    # (`Steps.unsaid`): the error, what is recorded, and the answer.
    local unsaid=""
    if [ -z "$response" ]; then
        unsaid=$(voice_steps unsaid "$steps_file" "$waiting") || unsaid=""
    fi
    # What it did, for a person; a caller that uses the text and could act on
    # it is told what it always was. `did` is the same after a sentence that
    # is whole without it, and empty for a run that called no tool.
    local so_far="" did=""
    if [ -z "$unsaid" ] && [ "$waiting" = "1" ] \
        && { [ "$exit_code" != "0" ] || [ -z "$response" ]; }; then
        so_far=$(voice_steps told "$steps_file" || true)
        begun && did="${so_far:+ $so_far}"
    fi
    rm -f "$output_file" "$stderr_file" "$steps_file"

    # Whether this turn FAILED, as the closed word the pool writes too
    # (timeout, auth, limit, empty, error); empty means it answered. What is
    # recorded is the same word, except for a run that closed without words.
    local fail_code="" recorded=""

    # What the CLI printed when it ended with an error is its own words and
    # not an answer: the account's usage limit, an overloaded service.
    # `ended` says which, and how a person is told: never asked about a run
    # that answered, whose words may be about somebody else's login.
    local refused=""
    if [ "$exit_code" != "0" ] && [ -n "$response" ]; then
        refused="$response"
        # What a run that was killed had printed is not why it ended.
        [ "$exit_code" -ge 124 ] && response=""
        local told
        told=$(printf '%s' "$response" | python3 \
            "${BRAIN_SCRIPTS_DIR:-/opt/scripts}/brain_run_journal.py" ended "$so_far") \
            || told=$'error\nSorry, Claude stopped before it could answer. Some of it may already have happened, so check before asking again.'
        fail_code="${told%%$'\n'*}"
        response="${told#*$'\n'}"
        case "$fail_code" in limit|auth) response="$response$did" ;; esac
        bashio::log.error "Claude ended [$req_id] with an error ($fail_code): ${refused:0:200}"
    fi

    if [ -n "$unsaid" ]; then
        fail_code="${unsaid%%$'\n'*}"
        unsaid="${unsaid#*$'\n'}"
        recorded="${unsaid%%$'\n'*}"
        response="${unsaid#*$'\n'}"
    fi

    # If response is empty, something went wrong — check stderr for clues
    if [ -z "$response" ]; then
        bashio::log.error "Empty response for [$req_id] after ${duration}s (exit=$exit_code)"
        bashio::log.error "Stderr: ${stderr_output:0:500}"
        if [ "$exit_code" -ge 124 ] 2>/dev/null && [ "$duration" -ge "$((claude_limit - 5))" ] 2>/dev/null; then
            local span="${claude_limit}-second"
            [ "$claude_limit" -ge 120 ] && [ $((claude_limit % 60)) = 0 ] && span="$((claude_limit / 60))-minute"
            response="Sorry, that timed out: it ran past its ${span} time limit and I stopped. ${so_far:-Some of it may have happened partly, so check before asking again.}"
            bashio::log.error "Claude process timed out (exit=$exit_code, limit=${claude_limit}s)"
            fail_code="timeout"
        elif echo "$stderr_output" | grep -qi "not logged in\|please log in\|authentication"; then
            response="Claude is not signed in. ${AUTH_REMEDY}$did"
            fail_code="auth"
        elif echo "$stderr_output" | grep -qi "/api/mcp\|invalid authentication.*mcp"; then
            response="Claude encountered a broken MCP server connection (/api/mcp auth error). Restart the brAIn add-on to clean it up.$did"
            bashio::log.error "Detected /api/mcp auth error — running deep MCP cleanup for the next request"
            verify_mcp_config_full
            fail_code="error"
        elif echo "$stderr_output" | grep -qi "permission\|not allowed\|denied"; then
            response="Claude encountered a permission error. Check the add-on logs for details.$did"
            fail_code="error"
        else
            response="Sorry, Claude didn't produce a response. Check the brAIn add-on logs for details."
            [ -n "$did" ] && response="Sorry, I stopped without an answer.$did"
            fail_code="empty"
        fi
    fi

    recorded="${recorded:-$fail_code}"

    # Log the response for debugging
    log_response_debug "$req_id" "$response" "$duration" "$stderr_output"

    bashio::log.info "Assist response [$req_id]: ${duration}s, ${#response} chars (session=$session_mode)${recorded:+ — $recorded}"

    # The answer or the promise, whichever took the folder first.
    local handed_off=0
    if [ -n "$promise_pid" ]; then
        if mkdir "$promised" 2>/dev/null; then
            kill "$promise_pid" 2>/dev/null || true
        else
            handed_off=1
        fi
        wait "$promise_pid" 2>/dev/null || true
        rmdir "$promised" "$place" 2>/dev/null || true
    fi

    # Remember the session so the next turn of this conversation resumes it,
    # and that this one was cut off if it was. A new session whose run failed
    # before it got going may hold nothing to resume, so only the note stays.
    if [ -n "$session_file" ]; then
        local ran_in="${new_session:-$resume_session}" job=""
        case "$fail_code" in ''|timeout) ;; *) ran_in="$resume_session" ;; esac
        [ "$handed_off" = "1" ] && job="$req_id"
        printf '%s' "$carried" | jq -c --arg session "$ran_in" --arg asked "$text" \
                --arg job "$job" --rawfile answer <(printf '%s' "$response") --arg fail "$fail_code" \
                '{session: $session, asked: $asked, job: $job, answer: $answer,
                  error: ($fail != ""), seen: .seen}' \
            | voice_later end "$session_file" || true
    fi

    if [ "$handed_off" = "1" ]; then
        # A failure is told too: they were promised to hear.
        local undelivered
        if undelivered=$(jq -n --arg asked "$text" --rawfile text <(printf '%s' "$response") \
                --arg satellite "$satellite" --argjson context "${context_json:-{\}}" \
                '{asked: $asked, text: $text, satellite: $satellite,
                  person: $context.person}' \
                | voice_later deliver 2>&1); then
            bashio::log.info "Assist response [$req_id]: the later answer is with the panel"
        else
            bashio::log.warning "Assist response [$req_id]: the later answer was not delivered: $undelivered"
        fi
    else
        write_response "$req_id" "$response" "$fail_code"
        bashio::log.info "Assist response sent [$req_id]"
    fi

    # One journal row for the turn, after the answer is on its way — the
    # pool's `journal_turn` in shell, through the same module. The envelope
    # is not kept, so the session id stands in for it.
    local journal_py="${BRAIN_SCRIPTS_DIR:-/opt/scripts}/brain_run_journal.py"
    if [ -r "$journal_py" ]; then
        local outcome="ok" run_id="${new_session:-$resume_session}" mode="classic"
        local why="" ended=()
        # Not what it did: that is the house's, and a report quotes this row.
        [ -n "$fail_code" ] && why="${response%"$so_far"}" && why="${why:0:200}"
        [ "$handed_off" = "1" ] && mode="classic+later"
        case "$recorded" in
            '') outcome="ok" ;;
            auth|timeout) outcome="$recorded" ;;
            empty) outcome="error"; why="empty" ;;
            # The CLI's own words say when it reopens, which is what the
            # panel pauses its own runs to.
            limit) outcome="rate_limited"; why="${refused:0:200}" ;;
            *) outcome="error"; [ -n "$refused" ] && ended=(--extra "ended=${refused:0:200}") ;;
        esac
        (python3 "$journal_py" record voice "$outcome" --duration "$duration" \
            --model "${model:-}" --run-id "$run_id" \
            --error "$why" --extra "mode=$mode" "${ended[@]}" > /dev/null 2>&1 || true) &
    fi
}

# Watch for new request files using inotifywait if available, fall back to polling
listen_for_requests() {
    if command -v inotifywait >/dev/null 2>&1; then
        bashio::log.info "Using inotifywait for efficient file watching"

        # Process any files that arrived before we started watching
        # (process_request claims by rename, so the watcher can't double-pick)
        for req_file in "$REQUESTS_DIR"/*.json; do
            [ -f "$req_file" ] || continue
            process_request "$req_file" &
        done

        # Watch for new files
        inotifywait -m -e close_write -e moved_to --format '%w%f' "$REQUESTS_DIR" 2>/dev/null | while read -r filepath; do
            case "$filepath" in
                *.json)
                    process_request "$filepath" &
                    ;;
            esac
        done &
        # A watch that ends (no inotify watches left, killed) ends with an
        # error, which under `set -e` ended this script, and nothing starts
        # it again: voice was silent until the app restarted.
        wait "$!" || true
        bashio::log.warning "The request folder watch ended; polling the folder every 2s instead"
    else
        bashio::log.info "inotifywait not available, falling back to polling (2s)"
    fi

    while true; do
        for req_file in "$REQUESTS_DIR"/*.json; do
            [ -f "$req_file" ] || continue
            process_request "$req_file" &
        done
        sleep 2
    done
}

# Main
verify_mcp_config_full
cleanup_stale_files
# Pre-warm the area map and the names so the first voice command doesn't pay
# for them
(refresh_area_map >/dev/null 2>&1 || true) &
(get_names >/dev/null || true) &
listen_for_requests
