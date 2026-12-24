#!/usr/bin/with-contenv bashio

# ha-log - View Home Assistant logs
# Usage: ha-log [target] [lines] [options]
# Targets: core, supervisor, host, addons, errors, all

set -e

SUPERVISOR_TOKEN="${SUPERVISOR_TOKEN:-}"

# Colors
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m'

# One log as text. Core keeps no log file under a Supervisor, so all of them
# are read from the Supervisor's journal; a refusal is said, never shown as an
# empty log.
get_log() {
    local endpoint="$1" lines="$2" answer code
    answer=$(curl -sS -m 30 -w '\n%{http_code}' \
        -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" \
        -H "Accept: text/plain" \
        -H "Range: entries=:-${lines}:" \
        "http://supervisor${endpoint}" 2>&1) || true
    code="${answer##*$'\n'}"
    answer="${answer%$'\n'*}"
    case "$code" in
        2??) printf '%s\n' "$answer" ;;
        *)
            echo -e "${RED}Could not read ${endpoint}: ${answer:-HTTP ${code}}${NC}" >&2
            return 1
            ;;
    esac
}

show_log() {
    local title="$1" endpoint="$2" lines="$3"
    echo -e "${BLUE}=== ${title} (last ${lines} lines) ===${NC}"
    echo ""
    local log_content
    log_content=$(get_log "$endpoint" "$lines") || return 1
    if [ -n "$log_content" ]; then
        echo "$log_content" | tail -n "$lines"
    else
        echo -e "${YELLOW}No log content available${NC}"
    fi
}

ERROR_WORDS="(error|exception|traceback|warning|critical|fatal)"
ERROR_LINES=1000

show_errors() {
    echo -e "${RED}=== Errors and warnings in the last ${ERROR_LINES} lines of the Core log ===${NC}"
    echo ""
    local log_content
    log_content=$(get_log "/core/logs" "$ERROR_LINES") || return 1
    echo "$log_content" | grep -i -E "$ERROR_WORDS" | tail -50 \
        | grep . || echo -e "${GREEN}None found${NC}"
}

show_all() {
    local lines="${1:-30}" failed=0
    show_log "Home Assistant Core Logs" "/core/logs" "$lines" || failed=1
    echo ""
    show_log "Supervisor Logs" "/supervisor/logs" "$lines" || failed=1
    echo ""
    show_errors || failed=1
    return "$failed"
}

follow_log() {
    curl -fsSN \
        -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" \
        -H "Accept: text/plain" \
        -H "Range: entries=:-20:" \
        "http://supervisor${1}/follow"
}

show_help() {
    echo -e "${BLUE}ha-log${NC} - View Home Assistant logs"
    echo ""
    echo "Usage: ha-log [target] [lines] [options]"
    echo ""
    echo "Targets:"
    echo "  core           Home Assistant core logs (the default)"
    echo "  supervisor     Supervisor logs"
    echo "  host           Host system logs"
    echo "  addon <slug>   Specific add-on logs (default: self)"
    echo "  errors         Errors and warnings in the core logs"
    echo "  all            Show core + supervisor + errors"
    echo ""
    echo "Options:"
    echo "  -f, --follow   Follow logs in real-time (not "all")"
    echo "  -n <lines>     Number of lines to show (default: 100); a number on its"
    echo "                 own means the same"
    echo ""
    echo "Examples:"
    echo "  ha-log core"
    echo "  ha-log core -f"
    echo "  ha-log core -n 50"
    echo "  ha-log errors"
    echo "  ha-log addon core_mosquitto"
    echo "  ha-log addon core_mosquitto 500"
    echo "  ha-log all"
}

# Parse arguments
case "${1:-}" in
    ""|-f|--follow|-n) target="core" ;;
    *[!0-9]*) target="$1"; shift ;;
    *) target="core" ;;
esac

follow=false
lines=100
addon_slug=""

while [ $# -gt 0 ]; do
    case "$1" in
        -f|--follow)
            follow=true
            shift
            ;;
        -n)
            lines="${2:-100}"
            shift 2
            ;;
        *[!0-9]*)
            addon_slug="$1"
            shift
            ;;
        *)
            lines="${1:-$lines}"
            shift
            ;;
    esac
done

if [ "$target" = "help" ] || [ "$target" = "--help" ] || [ "$target" = "-h" ]; then
    show_help
    exit 0
fi

case "$target" in
    core)         title="Home Assistant Core Logs"; endpoint="/core/logs" ;;
    supervisor)   title="Supervisor Logs"; endpoint="/supervisor/logs" ;;
    host)         title="Host Logs"; endpoint="/host/logs" ;;
    addon|addons)
        title="Add-on Logs: ${addon_slug:-self}"
        endpoint="/addons/${addon_slug:-self}/logs"
        ;;
    errors|error) title="Errors and warnings in the Core log"; endpoint="/core/logs" ;;
    all)
        if [ "$follow" = true ]; then
            echo -e "${RED}Follow one log at a time, for example: ha-log core -f${NC}" >&2
            exit 1
        fi
        show_all "$lines"
        exit
        ;;
    *)
        echo -e "${RED}Unknown target: ${target}${NC}"
        echo ""
        show_help
        exit 1
        ;;
esac

if [ "$follow" = true ]; then
    echo -e "${CYAN}Following: ${title} (Ctrl+C to stop)...${NC}"
    echo ""
    case "$target" in
        error*)
            set -o pipefail
            shopt -s nocasematch
            follow_log "$endpoint" | while IFS= read -r line; do
                if [[ "$line" =~ $ERROR_WORDS ]]; then printf '%s\n' "$line"; fi
            done
            ;;
        *) follow_log "$endpoint" ;;
    esac
elif [[ "$target" == error* ]]; then
    show_errors
else
    show_log "$title" "$endpoint" "$lines"
fi
