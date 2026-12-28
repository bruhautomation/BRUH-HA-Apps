#!/usr/bin/with-contenv bashio
# ============================================================================
# BRUH Garden — a spray decision engine for a home orchard and garden
#
# Startup order is main() at the bottom. Two processes run for the life of
# the add-on: the Next.js app on loopback, and the gateway on the ingress port
# in front of it. If either exits, the other is stopped and the add-on exits,
# so the Supervisor restarts the pair rather than leaving half of it up.
# ============================================================================
set -o pipefail

export GARDEN_HOME="/opt/bruh-garden"
export GARDEN_SHARED="/config/.bruh_garden"

# The ingress port is pinned (config.yaml's watchdog names it): the network is
# bridged and nothing is published, so the port lives in the container's own
# namespace and cannot collide with anything on the host.
export GARDEN_PORT=8101
export GARDEN_APP_PORT=3000

APP_BUILD="${GARDEN_HOME}/app-build"
APP_DIR="${GARDEN_HOME}/app"

resolve_addon_version() {
    local candidate="${ADDON_VERSION:-}"
    if [ -z "${candidate}" ] || [ "${candidate}" = "{{ version }}" ] || [ "${candidate}" = "dev" ]; then
        candidate=$(sed -n 's/^version:[[:space:]]*"\{0,1\}\([^"]*\)"\{0,1\}[[:space:]]*$/\1/p' \
            "${GARDEN_HOME}/config.yaml" 2>/dev/null | head -1)
    fi
    ADDON_VERSION="${candidate:-unknown}"
    export ADDON_VERSION
}

load_config() {
    ENABLE_HA_INTEGRATION=$(bashio::config 'enable_ha_integration' 'true')
    INSTALL_MORPH_CARDS=$(bashio::config 'install_morph_cards' 'true')
    USE_HA_LOCATION=$(bashio::config 'use_home_assistant_location' 'true')
    local level
    level=$(bashio::config 'log_level' 'info')
    bashio::log.level "${level}"
}

# ----------------------------------------------------------------------------
# Supervisor lookups. Each answers empty rather than failing, so the add-on
# still starts (at `/`, with its own location) on a machine with no
# Supervisor to ask — a local `docker run`, say.
# ----------------------------------------------------------------------------
supervisor_get() {
    [ -n "${SUPERVISOR_TOKEN:-}" ] || return 0
    curl -fsS --max-time 10 -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" "http://supervisor$1" 2>/dev/null || true
}

resolve_ingress() {
    local info
    info=$(supervisor_get /addons/self/info)
    GARDEN_BASE_PATH=$(jq -r '.data.ingress_entry // empty' <<<"${info}" 2>/dev/null)
    ADDON_HOSTNAME=$(jq -r '.data.hostname // empty' <<<"${info}" 2>/dev/null)
    # The app was built under a placeholder; this path goes over it. Anything
    # that is not a plain path is refused here and again in prepare-base.mjs.
    if [ -n "${GARDEN_BASE_PATH}" ] && ! [[ "${GARDEN_BASE_PATH}" =~ ^(/[A-Za-z0-9_.-]+)+$ ]]; then
        bashio::log.error "The Supervisor gave an ingress path BRUH Garden will not use: ${GARDEN_BASE_PATH}"
        GARDEN_BASE_PATH=""
    fi
    export GARDEN_BASE_PATH
    bashio::log.info "Panel path: ${GARDEN_BASE_PATH:-/}"
}

# Home Assistant's own location. After a reboot this app starts before Home
# Assistant does, and its answer is not there yet: the last one it gave stands
# in, since a house does not move. Only with none kept yet does the start wait.
readonly LOCATION_FILE="/data/location.json"

core_location() {
    supervisor_get /core/api/config \
        | jq -ce 'select((.latitude | type) == "number" and (.longitude | type) == "number")
            | {latitude, longitude, time_zone}' 2>/dev/null || true
}

resolve_location() {
    if [ "${USE_HA_LOCATION}" != "true" ]; then
        bashio::log.info "Using BRUH Garden's built-in location (use_home_assistant_location is off)"
        return 0
    fi
    local cfg lat lon tz
    cfg=$(core_location)
    if [ -z "${cfg}" ] && [ -n "${SUPERVISOR_TOKEN:-}" ] && [ ! -s "${LOCATION_FILE}" ]; then
        bashio::log.info "Waiting for Home Assistant to give its location"
        local tries=0
        while [ -z "${cfg}" ] && [ "${tries}" -lt 36 ]; do
            sleep 5
            cfg=$(core_location)
            tries=$((tries + 1))
        done
    fi
    if [ -n "${cfg}" ]; then
        # Whole or not at all: a half-written file would be read on the next start.
        if printf '%s\n' "${cfg}" > "${LOCATION_FILE}.new"; then
            mv -f "${LOCATION_FILE}.new" "${LOCATION_FILE}"
        fi
    elif [ -s "${LOCATION_FILE}" ]; then
        cfg=$(cat "${LOCATION_FILE}")
        bashio::log.info "Home Assistant is not answering yet; using the location it last gave"
    fi
    lat=$(jq -r '.latitude // empty' <<<"${cfg}" 2>/dev/null)
    lon=$(jq -r '.longitude // empty' <<<"${cfg}" 2>/dev/null)
    tz=$(jq -r '.time_zone // empty' <<<"${cfg}" 2>/dev/null)
    if [ -n "${lat}" ] && [ -n "${lon}" ]; then
        export GARDEN_LATITUDE="${lat}" GARDEN_LONGITUDE="${lon}"
        bashio::log.info "Forecasts for Home Assistant's location"
    else
        bashio::log.warning "Could not read Home Assistant's location; using BRUH Garden's built-in one"
    fi
    if [ -n "${tz}" ]; then
        export GARDEN_TIMEZONE="${tz}" TZ="${tz}"
    fi
}

# ----------------------------------------------------------------------------
# The database and the token. The database is /data/garden.db — in every
# Home Assistant backup, which is why it lives there. The token is what the
# bruh_garden integration sends to /api/ha/*; it lives in /config because Core
# has to read it, and it is regenerated if it goes missing.
# ----------------------------------------------------------------------------
prepare_filesystem() {
    mkdir -p /data "${GARDEN_SHARED}"
    bring_garden_over
    chown garden:garden /data
    chown garden:garden "${GARDEN_SHARED}"
    chmod 0700 "${GARDEN_SHARED}"
    local token="${GARDEN_SHARED}/api_token"
    if [ ! -s "${token}" ]; then
        head -c 48 /dev/urandom | base64 | tr -d '/+=\n' > "${token}"
        bashio::log.info "Wrote a new API token for the bruh_garden integration"
    fi
    chown garden:garden "${token}"
    chmod 0600 "${token}"
    export GARDEN_HA_TOKEN_FILE="${token}"
    export GARDEN_DB_PATH=/data/garden.db
    export GARDEN_CHANGELOG="${GARDEN_HOME}/CHANGELOG.md"
}

# Until 0.4.0 this app was GardenRX, with an id of its own, so an install that
# had it starts here with an empty /data. The first start copies the garden out
# of GardenRX (gateway/bring-over.mjs) and the app loads the copy as it opens.
# While GardenRX is installed and its garden has not been copied this waits
# rather than start: an empty garden would look like a lost one. Uninstalling
# GardenRX ends the wait. The copy stays in /data.
readonly BROUGHT_OVER="/data/brought-over.json"

bring_garden_over() {
    export GARDEN_BRING_OVER="${BROUGHT_OVER}"
    [ -n "${SUPERVISOR_TOKEN:-}" ] || return 0
    if [ -e /data/garden.db ] || [ -e "${BROUGHT_OVER}" ]; then
        return 0
    fi
    local slug="" answer code info state host version said=""
    while true; do
        [ -n "${slug}" ] || slug=$(supervisor_get /addons/self/info | jq -r '.data.slug // empty' 2>/dev/null)
        code=000 info=""
        if [ -n "${slug}" ]; then
            answer=$(curl -sS --max-time 10 -w '\n%{http_code}' -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" \
                "http://supervisor/addons/${slug%%_*}_gardenrx/info" 2>/dev/null) || true
            code=${answer##*$'\n'} info=${answer%$'\n'*}
        fi
        case "${code}" in
            200)
                version=$(jq -r '.data.version // empty' <<<"${info}" 2>/dev/null)
                state=$(jq -r '.data.state // empty' <<<"${info}" 2>/dev/null)
                host=$(jq -r '.data.hostname // empty' <<<"${info}" 2>/dev/null)
                # In the store but not installed.
                [ -n "${version}" ] || return 0
                if [ "${state}" = "started" ]; then
                    bashio::log.info "Copying your garden from GardenRX ${version}"
                    if node "${GARDEN_HOME}/gateway/bring-over.mjs" "http://${host}:8101" "${version}" "${BROUGHT_OVER}"; then
                        bashio::log.info "Your garden is copied. Check it here, then uninstall GardenRX"
                        return 0
                    fi
                    said=""
                elif [ "${said}" != "start" ]; then
                    said="start"
                    bashio::log.warning "GardenRX is installed but not running. Start it, so your garden can be copied from it. If you do not want its garden, uninstall it"
                fi
                ;;
            400|404)
                return 0
                ;;
            *)
                # Every GardenRX left this folder, so without it there is nothing to wait for.
                [ -d /config/.gardenrx ] || return 0
                [ "${said}" = "ask" ] || bashio::log.warning "Waiting for the Supervisor to say whether GardenRX is installed (HTTP ${code})"
                said="ask"
                ;;
        esac
        sleep 10
    done
}

prepare_app() {
    if ! node "${GARDEN_HOME}/gateway/prepare-base.mjs" "${APP_BUILD}" "${APP_DIR}" "${GARDEN_BASE_PATH}"; then
        bashio::log.fatal "Could not mount the app at ${GARDEN_BASE_PATH:-/}"
        exit 1
    fi
    # Next writes its own cache under .next.
    chown -R garden:garden "${APP_DIR}"
}

# ----------------------------------------------------------------------------
# A restart of Home Assistant is owed only when the integration code it runs
# differs from the code deployed: the manifest's version moves with every
# release, the code does not. integration_fingerprint is the shell twin of
# the integration's fingerprint.py (the files Core reads at load, without
# the manifest's version line or a VERSION = "x.y.z" line, never frontend/
# or brand/), and the integration records the fingerprint of what it
# loaded in its record file.
# tests/test_integration_fingerprint.py holds the two to one answer.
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

# "needed" when Home Assistant has to restart to run the integration in
# $1, "no" when the record ($2, written by the integration as it loaded)
# names the same code. A record without a fingerprint was written by an
# older integration, which cannot say what it loaded: that is a restart,
# once, after which the record carries one.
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
    local src="${GARDEN_HOME}/custom_components/bruh_garden"
    local dst="/config/custom_components/bruh_garden"
    mkdir -p /config/custom_components
    local src_ver dst_ver
    src_ver=$(jq -r '.version' "${src}/manifest.json" 2>/dev/null || echo "unknown")
    dst_ver=$(jq -r '.version' "${dst}/manifest.json" 2>/dev/null || echo "none")
    local src_fp
    src_fp=$(integration_fingerprint "${src}" || true)
    if [ "${src_ver}" != "${dst_ver}" ] || [ "${src_fp}" != "$(integration_fingerprint "${dst}" || true)" ]; then
        [ -f "${dst}/manifest.json" ] || : > "${ANNOUNCE_AFTER_RESTART}"
        rm -rf "${dst}"
        cp -a "${src}" "${dst}"
        if [ "$(integration_restart_verdict "${src_fp}" "${GARDEN_SHARED}/integration.json")" = "needed" ]; then
            bashio::log.info "Deployed bruh_garden integration (${dst_ver} -> ${src_ver}); restart Home Assistant to load it"
        else
            bashio::log.info "Deployed bruh_garden integration (${dst_ver} -> ${src_ver}); Home Assistant already runs this code, so no restart is needed"
        fi
    else
        bashio::log.info "bruh_garden integration up-to-date (${src_ver})"
    fi
}

# Morph loads every file in /config/morph/cards by itself. Copied on every
# start so a card update reaches Morph with the add-on update.
install_morph_cards() {
    if [ "${INSTALL_MORPH_CARDS}" != "true" ] || [ ! -d /config/morph ]; then
        return 0
    fi
    local src="${GARDEN_HOME}/custom_components/bruh_garden/frontend/bruh-garden-cards.js"
    mkdir -p /config/morph/cards
    cp -f "${src}" /config/morph/cards/bruh-garden.js
    rm -f /config/morph/cards/gardenrx.js
    chown --reference=/config/morph /config/morph/cards/bruh-garden.js 2>/dev/null || true
    bashio::log.info "Morph cards at /config/morph/cards (custom:morph-bruh-garden-harvest, -spray, -inventory)"
}

# Announce to the Supervisor so HA Core offers a one-click setup tile. The
# integration reaches the add-on by this hostname on the internal network.
announce_ha_discovery() {
    if [ "${ENABLE_HA_INTEGRATION}" != "true" ] || [ -z "${SUPERVISOR_TOKEN:-}" ] || [ -z "${ADDON_HOSTNAME:-}" ]; then
        return 0
    fi
    local payload code
    payload=$(jq -nc --arg host "${ADDON_HOSTNAME}" --argjson port "${GARDEN_PORT}" \
        '{service: "bruh_garden", config: {host: $host, port: $port}}')
    code=$(curl -sS -o /dev/null -w "%{http_code}" -X POST \
        -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" -H "Content-Type: application/json" \
        -d "${payload}" "http://supervisor/discovery" 2>/dev/null) || true
    case "${code}" in
        200|201|202) bashio::log.info "Announced bruh_garden to the Supervisor" ;;
        *) bashio::log.debug "Discovery announce returned HTTP ${code} (non-fatal)" ;;
    esac
}

graceful_shutdown() {
    bashio::log.info "Shutdown signal received; stopping BRUH Garden"
    [ -n "${GATEWAY_PID:-}" ] && kill "${GATEWAY_PID}" 2>/dev/null
    [ -n "${APP_PID:-}" ] && kill "${APP_PID}" 2>/dev/null
    exit 0
}

start() {
    bashio::log.info "Starting BRUH Garden"
    (
        cd "${APP_DIR}" || exit 1
        exec su-exec garden env HOSTNAME=127.0.0.1 PORT="${GARDEN_APP_PORT}" \
            node --disable-warning=ExperimentalWarning server.js
    ) &
    APP_PID=$!
    su-exec garden node "${GARDEN_HOME}/gateway/gateway.mjs" &
    GATEWAY_PID=$!

    # Whichever exits first takes the other down: a gateway with no app behind
    # it answers every request with a 502, and an app with no gateway is
    # unreachable, and either is better restarted whole.
    wait -n "${APP_PID}" "${GATEWAY_PID}"
    local status=$?
    bashio::log.error "BRUH Garden stopped (status ${status}); exiting so the Supervisor restarts it"
    kill "${APP_PID}" "${GATEWAY_PID}" 2>/dev/null
    exit 1
}

main() {
    resolve_addon_version
    bashio::log.info "================================================================"
    bashio::log.info " BRUH Garden v${ADDON_VERSION} starting"
    bashio::log.info "================================================================"
    trap graceful_shutdown TERM INT

    load_config
    resolve_ingress
    resolve_location
    prepare_filesystem
    prepare_app
    deploy_custom_integration
    install_morph_cards
    announce_when_findable announce_ha_discovery
    start
}

main "$@"
