#!/usr/bin/env bashio
# ============================================================================
# BRUH Books — the family's bookshelf
#
# Startup order is main() at the bottom. The panel is last because it is the
# foreground process, the ingress target and the port the tablets open.
# ============================================================================
set -o pipefail

export BOOKS_HOME="/opt/bruh-books"
export PANEL_DIR="${BOOKS_HOME}/panel"
export BOOKS_DATA="/data"
# Home Assistant's media folder: reachable by hand, and big enough for video.
export BOOKS_LIBRARY="/media/bruh-books"

# Pinned: config.yaml's watchdog, ingress and published port all name it.
export PANEL_PORT=8109

resolve_addon_version() {
    local candidate="${ADDON_VERSION:-}"
    if [ -z "${candidate}" ] \
       || [ "${candidate}" = "{{ version }}" ] \
       || [ "${candidate}" = "dev" ]; then
        candidate=$(python3 - <<'PY' 2>/dev/null
import yaml
try:
    with open("/opt/bruh-books/config.yaml") as f:
        print(yaml.safe_load(f).get("version", ""))
except Exception:
    pass
PY
)
    fi
    ADDON_VERSION="${candidate:-unknown}"
    export ADDON_VERSION
}

# The options are read from the file the Supervisor writes, not asked of its
# API: this add-on has no business with the Supervisor at all.
option() {
    python3 - "$1" "$2" <<'PY' 2>/dev/null
import json, sys
try:
    with open("/data/options.json") as f:
        value = json.load(f).get(sys.argv[1], sys.argv[2])
except Exception:
    value = sys.argv[2]
print(str(value).lower() if isinstance(value, bool) else value)
PY
}

load_config() {
    BOOKS_MANAGE_FROM_NETWORK=$(option manage_from_network false)
    BOOKS_LOG_LEVEL=$(option log_level info)
    export BOOKS_MANAGE_FROM_NETWORK BOOKS_LOG_LEVEL
}

prepare_filesystem() {
    mkdir -p "${BOOKS_DATA}"
    if ! mkdir -p "${BOOKS_LIBRARY}" 2>/dev/null; then
        bashio::log.error "Could not create ${BOOKS_LIBRARY}: is Home Assistant's media folder available?"
        return 1
    fi
    bashio::log.info "Library: ${BOOKS_LIBRARY} (Home Assistant's media/bruh-books)"
    if [ "${BOOKS_MANAGE_FROM_NETWORK}" = "true" ]; then
        bashio::log.warning "manage_from_network is on: anyone on the home network can add and remove books"
    fi
}

graceful_shutdown() {
    bashio::log.info "Shutdown signal received; stopping BRUH Books"
    # TERM lets the panel write down how far everyone has read.
    [ -n "${PANEL_PID:-}" ] && kill -TERM "${PANEL_PID}" 2>/dev/null && wait "${PANEL_PID}" 2>/dev/null
    exit 0
}

start_panel() {
    bashio::log.info "Starting the bookshelf on port ${PANEL_PORT}"
    python3 -u "${PANEL_DIR}/server.py" &
    PANEL_PID=$!
    wait "${PANEL_PID}"
    PANEL_STATUS=$?
    if [ "${PANEL_STATUS}" -ne 0 ]; then
        bashio::log.error "Panel exited with status ${PANEL_STATUS}"
    fi
    return "${PANEL_STATUS}"
}

main() {
    resolve_addon_version
    bashio::log.info "================================================================"
    bashio::log.info " BRUH Books v${ADDON_VERSION:-unknown} starting"
    bashio::log.info "================================================================"
    trap graceful_shutdown TERM INT
    load_config
    prepare_filesystem || exit 1
    start_panel
}

main "$@"
