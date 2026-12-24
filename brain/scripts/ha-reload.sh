#!/usr/bin/with-contenv bashio

# ha-reload - Reload Home Assistant configurations
# Usage: ha-reload [target]
# Targets: any domain this house has a reload service for, by its own name
#          (rest) or as people say it (automations), and themes,
#          custom_templates, core, all

set -e

SUPERVISOR_TOKEN="${SUPERVISOR_TOKEN:-}"

# Colors
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

# The domains with a reload service, one per line. Nothing when Home Assistant
# did not answer.
reloadable() {
    curl -s -m 20 -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" \
        "http://supervisor/core/api/services" 2>/dev/null \
        | jq -r '.[] | select(.services | has("reload")) | .domain' 2>/dev/null \
        | sort || true
}

reload_target() {
    local target="$1"
    local domain=""
    local service=""

    case "$target" in
        themes)
            domain="frontend"; service="reload_themes"
            ;;
        custom_templates)
            domain="homeassistant"; service="reload_custom_templates"
            ;;
        core)
            domain="homeassistant"; service="reload_core_config"
            ;;
        all)
            domain="homeassistant"; service="reload_all"
            ;;
        check|validate)
            echo -e "${BLUE}Checking configuration...${NC}"
            # The endpoint is check_config (POST .../config/core/check is a
            # 404 whose HTML body breaks jq, and set -e then kills the script
            # with no message). Check the HTTP status before parsing.
            local http_code body_file result
            body_file=$(mktemp)
            http_code=$(curl -s -o "$body_file" -w "%{http_code}" -X POST \
                -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" \
                -H "Content-Type: application/json" \
                "http://supervisor/core/api/config/core/check_config" 2>/dev/null) || http_code="000"
            result=$(cat "$body_file" 2>/dev/null)
            rm -f "$body_file"

            if [ "$http_code" != "200" ]; then
                echo -e "${RED}Config check API call failed (HTTP ${http_code})${NC}"
                if [ -n "$result" ]; then
                    echo "$result" | head -c 300
                    echo ""
                fi
                exit 1
            fi

            local valid errors
            valid=$(echo "$result" | jq -r '.result // "unknown"' 2>/dev/null) || valid="unknown"
            errors=$(echo "$result" | jq -r '.errors // empty' 2>/dev/null) || errors=""
            if [ "$valid" = "valid" ]; then
                echo -e "${GREEN}Configuration valid${NC}"
            else
                echo -e "${RED}Configuration errors:${NC}"
                if [ -n "$errors" ] && [ "$errors" != "null" ]; then
                    echo "$errors"
                else
                    echo "$result"
                fi
                exit 1
            fi
            return
            ;;
        *)
            local can
            can=$(reloadable)
            if [ -z "$can" ]; then
                echo -e "${RED}Home Assistant did not say what it can reload${NC}"
                exit 1
            fi
            for domain in "$target" "${target%s}"; do
                if grep -qxF -- "$domain" <<< "$can"; then
                    service="reload"
                    break
                fi
            done
            if [ -z "$service" ]; then
                echo -e "${RED}Unknown target:${NC} $target"
                echo ""
                echo "This house can reload:"
                printf '%s\n' all core custom_templates themes "$can" | sort | sed 's/^/  /'
                exit 1
            fi
            ;;
    esac

    echo -e "${BLUE}Reloading ${target}...${NC}"

    local http_code
    local body
    body=$(curl -s -w "\n%{http_code}" -X POST \
        -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" \
        -H "Content-Type: application/json" \
        "http://supervisor/core/api/services/${domain}/${service}" \
        -d '{}')

    http_code=$(echo "$body" | tail -1)
    body=$(echo "$body" | sed '$d')

    if [ "$http_code" -ge 200 ] 2>/dev/null && [ "$http_code" -lt 300 ] 2>/dev/null; then
        echo -e "${GREEN}Successfully reloaded ${target}${NC}"
    else
        echo -e "${RED}Failed to reload ${target} (HTTP ${http_code})${NC}"
        echo "$body"
        exit 1
    fi
}

show_help() {
    echo -e "${BLUE}ha-reload${NC} - Reload Home Assistant configurations"
    echo ""
    echo "Usage: ha-reload <target>"
    echo ""
    echo "Targets:"
    echo "  automations    Reload automation configurations"
    echo "  scripts        Reload script configurations"
    echo "  scenes         Reload scene configurations"
    echo "  templates      Reload template entities"
    echo "  themes         Reload the themes"
    echo "  custom_templates  Reload the templates in the custom_templates folder"
    echo "  core           Reload core configuration"
    echo "  all            Reload all configurations"
    echo "  <domain>       Reload any other domain that can be (rest, input_boolean, ...);"
    echo "                 an unknown one lists what this house can reload"
    echo "  check          Validate configuration without reloading"
    echo ""
    echo "Examples:"
    echo "  ha-reload automations"
    echo "  ha-reload all"
    echo "  ha-reload check"
}

# Main
target="${1:-}"

if [ -z "$target" ] || [ "$target" = "help" ] || [ "$target" = "--help" ] || [ "$target" = "-h" ]; then
    show_help
    exit 0
fi

reload_target "$target"
