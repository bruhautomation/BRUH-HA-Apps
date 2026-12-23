#!/usr/bin/env bash

# ha-entity — Read Home Assistant entities, and set one
# Usage:
#   ha-entity get <entity_id>           — Get current state
#   ha-entity set <entity_id> <state>   — Set it: on/off, a number, an option or a text
#   ha-entity list [domain]             — List entities, optionally filtered
#   ha-entity search <pattern>          — Search entities by name/id

set -euo pipefail

SUPERVISOR_TOKEN="${SUPERVISOR_TOKEN:-}"
HA_API="http://supervisor/core/api"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

usage() {
    cat << 'EOF'
ha-entity — Read Home Assistant entities, and set one

Usage:
  ha-entity get <entity_id>           Get current state and attributes
  ha-entity set <entity_id> <state>   Set it: on or off, a number, an option or a text
  ha-entity list [domain]             List entities, optionally filtered by domain
  ha-entity search <pattern>          Search entities by name or ID

Examples:
  ha-entity get light.kitchen
  ha-entity set light.kitchen on
  ha-entity set input_number.target 21.5
  ha-entity list light
  ha-entity search kitchen
EOF
    exit "${1:-0}"
}

check_token() {
    if [ -z "$SUPERVISOR_TOKEN" ]; then
        echo -e "${RED}Error: SUPERVISOR_TOKEN not set. Are you running inside the add-on?${NC}" >&2
        exit 1
    fi
}

# Align tab-separated columns. column(1) is not in the add-on image, so a
# pipeline ending in `| column` dies with exit 127 after all the data work
# succeeded — format with awk instead (busybox-compatible, no %-*s).
format_table() {
    awk -F'\t' '
        {
            lines[NR] = $0
            for (i = 1; i <= NF; i++) if (length($i) > w[i]) w[i] = length($i)
        }
        END {
            for (r = 1; r <= NR; r++) {
                n = split(lines[r], f, "\t")
                out = ""
                for (i = 1; i < n; i++) out = out sprintf("%-" w[i] "s  ", f[i])
                print out f[n]
            }
        }'
}

# Fetch /states and fail loudly if the API is unreachable or returns junk,
# instead of letting downstream jq produce an empty (and misleading) result.
fetch_states() {
    local response
    response=$(api_get "/states") || true
    if [ -z "$response" ]; then
        echo -e "${RED}Error: could not reach the Home Assistant API${NC}" >&2
        exit 1
    fi
    if ! echo "$response" | jq -e 'type == "array"' >/dev/null 2>&1; then
        echo -e "${RED}Error: unexpected API response: $(echo "$response" | head -c 200)${NC}" >&2
        exit 1
    fi
    printf '%s' "$response"
}

api_get() {
    local endpoint="$1"
    curl -s -X GET \
        -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" \
        -H "Content-Type: application/json" \
        "${HA_API}${endpoint}" 2>/dev/null
}

api_post() {
    local endpoint="$1"
    # NOTE: not ${2:-{}} — bash closes the expansion at the first `}`,
    # appending a literal `}` to every supplied payload.
    local data="${2:-"{}"}"
    curl -s -w "${3:-}" -X POST \
        -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" \
        -H "Content-Type: application/json" \
        -d "$data" \
        "${HA_API}${endpoint}" 2>/dev/null
}

cmd_get() {
    local entity_id="$1"
    local response
    response=$(api_get "/states/${entity_id}")

    # Check for error
    if echo "$response" | jq -e '.message' >/dev/null 2>&1; then
        echo -e "${RED}Error: $(echo "$response" | jq -r '.message')${NC}" >&2
        exit 1
    fi

    echo -e "${CYAN}Entity: ${entity_id}${NC}"
    echo "$response" | jq -r '
        "State: \(.state)",
        "Last changed: \(.last_changed)",
        "Last updated: \(.last_updated)",
        "",
        "Attributes:",
        (.attributes | to_entries[] | "  \(.key): \(.value)")
    ' 2>/dev/null || echo "$response"
}

# Setting goes through the service that does it. POSTing a state to Core only
# rewrites what it shows: the device does not move and its attributes go.
cmd_set() {
    local entity_id="$1"
    local state="$2"
    local domain="${entity_id%%.*}"
    local service key=""
    case "$domain:$state" in
        input_number:*|number:*|input_text:*|text:*) service="set_value"; key="value" ;;
        input_select:*|select:*) service="select_option"; key="option" ;;
        *:on)  service="turn_on" ;;
        *:off) service="turn_off" ;;
        *)
            echo -e "${RED}Error: '${state}' is not something 'set' can do for ${domain}. Call the service: ha service call ${domain}.<service> --data '{\"entity_id\":\"${entity_id}\"}'${NC}" >&2
            exit 1
            ;;
    esac

    # Core answers a call for an entity it does not have with success.
    local before
    before=$(api_get "/states/${entity_id}") || true
    if ! echo "$before" | jq -e '.state' >/dev/null 2>&1; then
        local why
        why=$(echo "$before" | jq -r '.message // empty' 2>/dev/null) || why="$before"
        echo -e "${RED}Error: ${entity_id}: ${why:-no answer from Home Assistant}${NC}" >&2
        exit 1
    fi

    local data response http_code
    data=$(jq -n --arg id "$entity_id" --arg key "$key" --arg value "$state" \
        '{entity_id: $id} + (if $key == "" then {} else {($key): $value} end)')
    echo -e "${CYAN}Calling ${domain}.${service} for ${entity_id}...${NC}"
    response=$(api_post "/services/${domain}/${service}" "$data" $'\n%{http_code}') || true
    http_code="${response##*$'\n'}"
    response="${response%$'\n'*}"
    if [ "$http_code" != "200" ]; then
        echo -e "${RED}Failed (HTTP ${http_code:-none}): $(echo "$response" | jq -r '.message // .' 2>/dev/null || echo "$response")${NC}" >&2
        exit 1
    fi
    echo -e "${GREEN}Done. ${entity_id} now reads: $(api_get "/states/${entity_id}" | jq -r '.state // "?"' 2>/dev/null)${NC}"
}

cmd_list() {
    local domain="${1:-}"
    local response
    response=$(fetch_states)

    if [ -n "$domain" ]; then
        echo -e "${CYAN}Entities in domain '${domain}':${NC}"
        local rows
        rows=$(echo "$response" | jq -r --arg d "${domain}." '
            [.[] | select(.entity_id | startswith($d))] |
            sort_by(.entity_id) |
            .[] |
            "\(.entity_id)\t\(.state)\t\(.attributes.friendly_name // "")"
        ')
        if [ -z "$rows" ]; then
            echo -e "${YELLOW}No entities in domain '${domain}'${NC}"
        else
            echo "$rows" | format_table
        fi
    else
        echo -e "${CYAN}All entities by domain:${NC}"
        echo "$response" | jq -r '
            [.[].entity_id] |
            map(split(".")[0]) |
            group_by(.) |
            map({domain: .[0], count: length}) |
            sort_by(-.count) |
            .[] |
            "  \(.domain): \(.count) entities"
        '
    fi
}

cmd_search() {
    local pattern="$1"
    echo -e "${CYAN}Searching for '${pattern}':${NC}"
    local response
    response=$(fetch_states)
    local rows
    rows=$(echo "$response" | jq -r --arg p "$pattern" '
        [.[] | select(
            (.entity_id | ascii_downcase | contains($p | ascii_downcase)) or
            ((.attributes.friendly_name // "") | ascii_downcase | contains($p | ascii_downcase))
        )] |
        sort_by(.entity_id) |
        .[] |
        "\(.entity_id)\t\(.state)\t\(.attributes.friendly_name // "")"
    ')
    if [ -z "$rows" ]; then
        echo -e "${YELLOW}No entities matched '${pattern}'${NC}"
    else
        echo "$rows" | format_table
    fi
}

# Main
[ "${1:-}" = "--help" ] || [ "${1:-}" = "-h" ] && usage
[ $# -lt 1 ] && usage

check_token

action="${1}"
shift

case "$action" in
    get)
        [ $# -lt 1 ] && { echo -e "${RED}Error: 'get' requires an <entity_id>${NC}" >&2; exit 1; }
        cmd_get "$1"
        ;;
    set)
        [ $# -lt 2 ] && { echo -e "${RED}Error: 'set' requires <entity_id> <state>${NC}" >&2; exit 1; }
        cmd_set "$1" "$2"
        ;;
    list)
        cmd_list "${1:-}"
        ;;
    search)
        [ $# -lt 1 ] && { echo -e "${RED}Error: 'search' requires a <pattern>${NC}" >&2; exit 1; }
        cmd_search "$1"
        ;;
    --help|-h)
        usage
        ;;
    *)
        echo -e "${RED}Unknown action: ${action}${NC}" >&2
        usage 1
        ;;
esac
