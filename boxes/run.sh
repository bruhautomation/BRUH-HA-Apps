#!/usr/bin/env bashio
# ============================================================================
# Boxes: the household's projects, kept in Home Assistant
#
# Startup order is main() at the bottom. The panel is last because it is the
# foreground process and the ingress target.
# ============================================================================
set -o pipefail

export BOXES_HOME="/opt/boxes"
export PANEL_DIR="${BOXES_HOME}/panel"
export BOXES_SHARED="/config/.boxes"
export BOXES_DATA="/data"
export BOXES_TOKEN_FILE="${BOXES_SHARED}/api_token"

# Pinned: no host networking, so the port lives in this container's own
# namespace and config.yaml's watchdog can name it.
export PANEL_PORT=8111

resolve_addon_version() {
    local candidate="${ADDON_VERSION:-}"
    if [ -z "${candidate}" ] \
       || [ "${candidate}" = "{{ version }}" ] \
       || [ "${candidate}" = "dev" ]; then
        candidate=$(python3 -c '
import yaml
try:
    with open("/opt/boxes/config.yaml") as f:
        print(yaml.safe_load(f).get("version", ""))
except Exception:
    pass
' 2>/dev/null)
    fi
    ADDON_VERSION="${candidate:-unknown}"
    export ADDON_VERSION
}

load_config() {
    ENABLE_HA_INTEGRATION=$(bashio::config 'enable_ha_integration' 'true')
    LOG_LEVEL=$(bashio::config 'log_level' 'info')
    INSTALL_MORPH_CARDS=$(bashio::config 'install_morph_cards' 'true')
    export BOXES_LOG_LEVEL="${LOG_LEVEL}"
}

supervisor_get() {
    [ -n "${SUPERVISOR_TOKEN:-}" ] || return 0
    curl -fsS --max-time 10 -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" "http://supervisor$1" 2>/dev/null || true
}

# ----------------------------------------------------------------------------
# The token the integration sends on /api/ha/*. Both sides read /config, so
# it never crosses a network to arrive; it is written once and kept, so a
# restart of the app does not log the integration out.
# ----------------------------------------------------------------------------
prepare_filesystem() {
    mkdir -p "${BOXES_DATA}" "${BOXES_SHARED}" 2>/dev/null \
        || bashio::log.warning "Could not create ${BOXES_SHARED}; the integration will have no token"
    if [ ! -s "${BOXES_TOKEN_FILE}" ]; then
        (umask 077; head -c 48 /dev/urandom | base64 | tr -d '/+=\n' > "${BOXES_TOKEN_FILE}")
        bashio::log.info "Wrote a new API token for the boxes integration"
    fi
    chmod 0600 "${BOXES_TOKEN_FILE}" 2>/dev/null || true
}

# ----------------------------------------------------------------------------
# A restart of Home Assistant is owed only when the integration code it runs
# differs from the code deployed. integration_fingerprint is the shell twin
# of the integration's fingerprint.py (the files Core reads at load, without
# the manifest's version line or a VERSION = "x.y.z" line, never frontend/
# or brand/); the integration records the fingerprint of what it loaded.
# Kept identical to bruh-twinkly/run.sh.
# ----------------------------------------------------------------------------
integration_fingerprint() {
    local dir="$1" listing
    [ -f "${dir}/manifest.json" ] || return 1
    listing=$(cd "${dir}" && find . \( -type d \( -name __pycache__ -o -name frontend -o -name brand -o -name www -o -name static -o -name '.?*' \) -prune \) \
            -o -type f ! -name '.*' \( -name '*.py' -o -name '*.json' -o -name '*.yaml' -o -name '*.yml' \) -print \
        | sed 's|^\./||' | LC_ALL=C sort | while IFS= read -r f; do
            if [ "${f}" = "manifest.json" ]; then
                printf '%s %s\n' "${f}" "$(grep -v -E '^[[:space:]]*"version"[[:space:]]*:' "${f}" | sha256sum | cut -d' ' -f1)"
            elif [ "${f%.py}" != "${f}" ]; then
                printf '%s %s\n' "${f}" "$(grep -v -E "^VERSION[[:space:]]*=[[:space:]]*[\"'][^\"']*[\"'][[:space:]]*\$" "${f}" | sha256sum | cut -d' ' -f1)"
            else
                printf '%s %s\n' "${f}" "$(sha256sum < "${f}" | cut -d' ' -f1)"
            fi
        done) || return 1
    printf 'f1-%s\n' "$(printf '%s\n' "${listing}" | sha256sum | cut -c1-16)"
}

integration_restart_verdict() {
    local src_fp="$1" record="$2" loaded_fp
    loaded_fp=$(jq -r '.fingerprint // empty' "${record}" 2>/dev/null || true)
    if [ -n "${src_fp}" ] && [ "${loaded_fp}" = "${src_fp}" ]; then
        echo "no"
    else
        echo "needed"
    fi
}

# ----------------------------------------------------------------------------
# Announce the integration ($1 is the function that does it) once Home
# Assistant can find it. Home Assistant looks for custom integrations only as
# it starts, and one announced before that is an error in its log, so the
# first copy leaves ANNOUNCE_AFTER_RESTART and the announcement waits. It is
# made while Home Assistant is DOWN: the Supervisor keeps it, and Home
# Assistant reads what is kept as it starts. Made as it comes back, it can
# fall between that read and the moment the Supervisor passes announcements
# on, and nobody sees it. .ha_run.lock, which Home Assistant (2025.10 on)
# writes as it starts, tells of a restart while this app was stopped.
# Kept identical in every BRUH run.sh that announces an integration.
# ----------------------------------------------------------------------------
ANNOUNCE_AFTER_RESTART="/data/.announce_after_restart"

announce_when_findable() {
    local announce="$1"
    if [ -e "${ANNOUNCE_AFTER_RESTART}" ] && [ ! /config/.ha_run.lock -nt "${ANNOUNCE_AFTER_RESTART}" ]; then
        bashio::log.info "The integration can be set up under Settings > Devices & services once Home Assistant has restarted"
        (
            core="" refused=0
            until [ "${refused}" = 1 ] || [ /config/.ha_run.lock -nt "${ANNOUNCE_AFTER_RESTART}" ]; do
                sleep 3
                [ -n "${core}" ] || core=$(curl -fsS --max-time 10 -H "Authorization: Bearer ${SUPERVISOR_TOKEN:-}" \
                    http://supervisor/core/info 2>/dev/null \
                    | jq -r '.data | select(.ip_address and .port) | "\(.ip_address)/\(.port)"' 2>/dev/null) || true
                [ -n "${core}" ] || continue
                # 1 is a refused connection: nothing listens. A slow answer is another number.
                refused=0
                timeout 5 bash -c ': > "/dev/tcp/$1"' _ "${core}" 2>/dev/null || refused=$?
            done
            "${announce}"
            rm -f "${ANNOUNCE_AFTER_RESTART}"
        ) &
        return 0
    fi
    "${announce}"
    rm -f "${ANNOUNCE_AFTER_RESTART}"
}

deploy_custom_integration() {
    if [ "${ENABLE_HA_INTEGRATION}" != "true" ]; then
        bashio::log.info "HA integration disabled; skipping custom_components deploy"
        return 0
    fi
    local src="${BOXES_HOME}/custom_components/boxes"
    local dst="/config/custom_components/boxes"
    if [ ! -d "${src}" ]; then
        bashio::log.warning "Custom integration source missing: ${src}"
        return 0
    fi
    mkdir -p /config/custom_components
    local src_ver dst_ver src_fp
    src_ver=$(jq -r '.version' "${src}/manifest.json" 2>/dev/null || echo "unknown")
    dst_ver=$(jq -r '.version' "${dst}/manifest.json" 2>/dev/null || echo "none")
    src_fp=$(integration_fingerprint "${src}" || true)
    if [ "${src_ver}" != "${dst_ver}" ] || [ "${src_fp}" != "$(integration_fingerprint "${dst}" || true)" ]; then
        [ -f "${dst}/manifest.json" ] || : > "${ANNOUNCE_AFTER_RESTART}"
        rm -rf "${dst}"
        cp -a "${src}" "${dst}"
        if [ "$(integration_restart_verdict "${src_fp}" "${BOXES_SHARED}/integration.json")" = "needed" ]; then
            bashio::log.info "Deployed boxes integration (${dst_ver} -> ${src_ver}); restart Home Assistant to load it"
        else
            bashio::log.info "Deployed boxes integration (${dst_ver} -> ${src_ver}); Home Assistant already runs this code, so no restart is needed"
        fi
    else
        bashio::log.info "boxes integration up-to-date (${src_ver})"
    fi
}

# The Morph cards. The integration serves the same file to Lovelace.
install_morph_cards() {
    if [ "${INSTALL_MORPH_CARDS}" != "true" ] || [ ! -d /config/morph ]; then
        return 0
    fi
    mkdir -p /config/morph/cards
    cp -f "${BOXES_HOME}/custom_components/boxes/frontend/boxes-cards.js" /config/morph/cards/boxes.js
    chown --reference=/config/morph /config/morph/cards/boxes.js 2>/dev/null || true
    bashio::log.info "Morph cards at /config/morph/cards (custom:morph-boxes-active, custom:morph-boxes-list)"
}

# Announce to the Supervisor so HA Core offers a one-click setup tile. The
# integration reaches the app by this hostname on the internal network.
announce_ha_discovery() {
    if [ "${ENABLE_HA_INTEGRATION}" != "true" ] || [ -z "${SUPERVISOR_TOKEN:-}" ]; then
        return 0
    fi
    local hostname payload code
    hostname=$(supervisor_get /addons/self/info | jq -r '.data.hostname // empty' 2>/dev/null)
    if [ -z "${hostname}" ]; then
        bashio::log.debug "No hostname from the Supervisor; skipping discovery"
        return 0
    fi
    payload=$(jq -nc --arg host "${hostname}" --argjson port "${PANEL_PORT}" \
        '{service: "boxes", config: {host: $host, port: $port}}')
    code=$(curl -sS -o /dev/null -w "%{http_code}" -X POST \
        -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" -H "Content-Type: application/json" \
        -d "${payload}" "http://supervisor/discovery" 2>/dev/null) || true
    case "${code}" in
        200|201|202) bashio::log.info "Announced boxes to the Supervisor" ;;
        *) bashio::log.debug "Discovery announce returned HTTP ${code} (non-fatal)" ;;
    esac
}

graceful_shutdown() {
    bashio::log.info "Shutdown signal received; stopping Boxes"
    # TERM lets the page finish the change it is writing.
    [ -n "${PANEL_PID:-}" ] && kill -TERM "${PANEL_PID}" 2>/dev/null && wait "${PANEL_PID}" 2>/dev/null
    exit 0
}

start_panel() {
    bashio::log.info "Starting the panel"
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
    bashio::log.info " Boxes v${ADDON_VERSION:-unknown} starting"
    bashio::log.info "================================================================"
    trap graceful_shutdown TERM INT
    load_config
    prepare_filesystem
    deploy_custom_integration
    install_morph_cards
    announce_when_findable announce_ha_discovery
    start_panel
}

main "$@"
