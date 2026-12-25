#!/usr/bin/with-contenv bashio
# ============================================================================
# BRUH Bambu Studio — Bambu Studio in the sidebar, and the printers under HA
#
# Startup order is main() at the bottom. The panel is last because it is the
# foreground process and the ingress target. It downloads Bambu Studio on
# first start (in the background — the panel answers straight away and shows
# the progress) and keeps it running on the virtual screen.
#
# Everything after the filesystem layout runs as the `bambu` user (UID 1000).
# Nothing here opens a device or binds a privileged port, so nothing needs
# root once /data is laid out.
# ============================================================================
set -o pipefail

export BAMBU_HOME="/opt/bruh-bambu"
export PANEL_DIR="${BAMBU_HOME}/panel"
export BAMBU_DATA="/data"
export BAMBU_ENV_FILE="/data/.bruh_bambu_env"
export BAMBU_SHARED="/config/.bruh_bambu"
export BAMBU_LIBRARY="/share/bambu"
export HOME="/data/home"
export DISPLAY=":1"
# Pinned: the port lives in this container's own namespace (no host
# networking), so it cannot collide and config.yaml's watchdog can name it.
export BAMBU_PANEL_PORT=8093
export BAMBU_VNC_PORT=5900

AS_BAMBU=(setpriv --reuid=1000 --regid=1000 --init-groups)
as_bambu() {
    "${AS_BAMBU[@]}" "$@"
}
PANEL_PID=""

resolve_addon_version() {
    local candidate="${ADDON_VERSION:-}"
    if [ -z "${candidate}" ] || [ "${candidate}" = "{{ version }}" ] \
       || [ "${candidate}" = "dev" ]; then
        candidate=$(python3 -c '
import yaml
try:
    with open("/opt/bruh-bambu/config.yaml") as f:
        print(yaml.safe_load(f).get("version", ""))
except Exception:
    pass
' 2>/dev/null)
    fi
    ADDON_VERSION="${candidate:-unknown}"
    export ADDON_VERSION
}

# Options are read once and exported, into this process tree and into the
# env file — the only route an option has into a process started later
# under `with-contenv`, which reloads the s6 environment.
load_config() {
    ENABLE_HA_INTEGRATION=$(bashio::config 'enable_ha_integration' 'true')
    INSTALL_LOVELACE_CARD=$(bashio::config 'install_lovelace_card' 'true')
    INSTALL_MORPH_CARD=$(bashio::config 'install_morph_card' 'true')
    BAMBU_STUDIO_VERSION=$(bashio::config 'bambu_studio_version' 'latest')
    BAMBU_APPIMAGE_URL=$(bashio::config 'appimage_url' '')
    SCREEN_RESOLUTION=$(bashio::config 'screen_resolution' '1600x900')
    BAMBU_LOG_LEVEL=$(bashio::config 'log_level' 'info')
    [ "${BAMBU_APPIMAGE_URL}" = "null" ] && BAMBU_APPIMAGE_URL=""
    bashio::log.level "${BAMBU_LOG_LEVEL}"
    export ENABLE_HA_INTEGRATION INSTALL_LOVELACE_CARD INSTALL_MORPH_CARD BAMBU_STUDIO_VERSION BAMBU_APPIMAGE_URL \
           SCREEN_RESOLUTION BAMBU_LOG_LEVEL
    {
        {
            echo "export BAMBU_STUDIO_VERSION='${BAMBU_STUDIO_VERSION}'"
            echo "export BAMBU_APPIMAGE_URL='${BAMBU_APPIMAGE_URL}'"
            echo "export BAMBU_LOG_LEVEL='${BAMBU_LOG_LEVEL}'"
            echo "export BAMBU_PANEL_PORT='${BAMBU_PANEL_PORT}'"
            echo "export ADDON_VERSION='${ADDON_VERSION}'"
        } > "${BAMBU_ENV_FILE}"
    } || bashio::log.warning "Could not write ${BAMBU_ENV_FILE}"
}

# /data, the shared folder and the library, created as root and handed to
# `bambu` before anything starts as that user: root can write a bambu-owned
# file and the reverse does not hold, and the failure is silent.
prepare_filesystem() {
    mkdir -p /data/home /data/secrets /data/bambu-studio /data/logs /data/thumbs \
             "${BAMBU_SHARED}/requests" "${BAMBU_SHARED}/responses" "${BAMBU_SHARED}/camera"
    chmod 700 /data/secrets
    # Not recursive over bambu-studio/: the installer already wrote it as
    # bambu, and walking 200 MB of slicer on every boot buys nothing.
    chown bambu:bambu /data /data/home /data/secrets /data/bambu-studio /data/logs /data/thumbs
    find /data -maxdepth 1 -type f -exec chown bambu:bambu {} + 2>/dev/null || true
    chown -R bambu:bambu /data/home /data/secrets "${BAMBU_SHARED}" 2>/dev/null || true
    if mkdir -p "${BAMBU_LIBRARY}/sliced" 2>/dev/null; then
        # The folders, not the files in them: Samba writes as root, and a file
        # in a folder of root's could not be deleted from the panel.
        find "${BAMBU_LIBRARY}" -type d ! -user bambu -exec chown bambu:bambu {} + 2>/dev/null || true
    else
        bashio::log.warning "Could not create ${BAMBU_LIBRARY}; is /share mapped?"
    fi
    # openbox reads its config from the user's home.
    mkdir -p /data/home/.config/openbox
    cp -f "${BAMBU_HOME}/openbox-rc.xml" /data/home/.config/openbox/rc.xml
    chown -R bambu:bambu /data/home/.config
}

# What a stop in the middle of a write left behind. Every file here is written
# beside itself as .tmp and renamed, and nothing of the app is running yet, so
# a .tmp is nobody's. Home Assistant writes into requests/ at any moment: only
# one it has long given up on goes. In the library, which is people's own
# folder, only a name bambu_atomic.py makes. Bambu Studio's home is its own.
sweep_scratch() {
    local shared="${BAMBU_SHARED}"
    find "${shared}" -path "${shared}/requests" -prune -o -type f -name '*.tmp' -exec rm -f {} + || true
    find "${shared}/requests" -type f -name '.*.tmp' -mmin +1 -exec rm -f {} + || true
    find "${BAMBU_DATA}" \( -path "${BAMBU_DATA}/home" -o -path "${BAMBU_DATA}/bambu-studio" \) -prune \
        -o -type f -name '*.tmp' -exec rm -f {} + || true
    [ ! -d "${BAMBU_LIBRARY}" ] || find "${BAMBU_LIBRARY}" -type f -regextype posix-extended \
        -regex '.*/\.[^/]+\.[0-9a-f]{16}\.tmp' -exec rm -f {} + || true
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
    local src="${BAMBU_HOME}/custom_components/bruh_bambu"
    local dst="/config/custom_components/bruh_bambu"
    mkdir -p /config/custom_components
    local src_ver dst_ver
    src_ver=$(jq -r '.version' "${src}/manifest.json" 2>/dev/null || echo "unknown")
    dst_ver=$(jq -r '.version' "${dst}/manifest.json" 2>/dev/null || echo "none")
    local src_fp
    src_fp=$(integration_fingerprint "${src}" || true)
    if [ "${src_ver}" != "${dst_ver}" ] || [ "${src_fp}" != "$(integration_fingerprint "${dst}" || true)" ]; then
        # Whether Home Assistant needs a restart for it is the panel's to
        # say (ha_setup.py), by the same fingerprint.
        bashio::log.info "Deploying bruh_bambu integration (${dst_ver} -> ${src_ver})"
        [ -f "${dst}/manifest.json" ] || : > "${ANNOUNCE_AFTER_RESTART}"
        rm -rf "${dst}"
        cp -a "${src}" "${dst}"
    else
        bashio::log.info "bruh_bambu integration up-to-date (${src_ver})"
    fi
}

# The printer card: one file, two hosts. /config/www is what Core serves as
# /local (the integration registers it with the frontend); Morph loads every
# file in /config/morph/cards by itself. Copied on every start, because an
# old card against a new integration is a dashboard that quietly breaks —
# and again every two minutes (keep_cards_current), because Morph installed
# AFTER this add-on started would otherwise not get one until a restart.
# Only a file that changed is written: Morph reloads a card whose file moved.
install_cards() {
    local src="${BAMBU_HOME}/lovelace/bruh-bambu-card.js" quiet="${1:-}"
    [ -f "${src}" ] || return 0
    if [ "${INSTALL_LOVELACE_CARD}" != "true" ]; then
        # The integration registers the card for as long as the file is there.
        if [ -f /config/www/bruh_bambu/bruh-bambu-card.js ]; then
            rm -f /config/www/bruh_bambu/bruh-bambu-card.js
            bashio::log.info "Removed the printer card (install_lovelace_card is off)"
        fi
    elif mkdir -p /config/www/bruh_bambu 2>/dev/null; then
        if ! cmp -s "${src}" /config/www/bruh_bambu/bruh-bambu-card.js; then
            cp -f "${src}" /config/www/bruh_bambu/bruh-bambu-card.js
            bashio::log.info "Printer card at /local/bruh_bambu/bruh-bambu-card.js"
        elif [ -z "${quiet}" ]; then
            bashio::log.info "Printer card at /local/bruh_bambu/bruh-bambu-card.js (current)"
        fi
    fi
    if [ "${INSTALL_MORPH_CARD}" = "true" ] && [ -d /config/morph ]; then
        mkdir -p /config/morph/cards
        if ! cmp -s "${src}" /config/morph/cards/bruh-bambu-printer.js; then
            cp -f "${src}" /config/morph/cards/bruh-bambu-printer.js
            # Morph's own user edits these files; hand it over like the rest.
            chown --reference=/config/morph /config/morph/cards/bruh-bambu-printer.js 2>/dev/null || true
            bashio::log.info "Morph printer card at /config/morph/cards (custom:morph-bambu-printer)"
        fi
    fi
}

# A copy that fails ends that copy, not the loop (see keep_running).
keep_cards_current() {
    (
        set +e
        while true; do
            sleep 120
            (set -e; install_cards quiet)
        done
    ) &
}

announce_ha_discovery() {
    [ "${ENABLE_HA_INTEGRATION}" = "true" ] || return 0
    [ -n "${SUPERVISOR_TOKEN:-}" ] || return 0
    local code
    code=$(curl -sS -o /dev/null -w "%{http_code}" -X POST \
        -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" \
        -H "Content-Type: application/json" \
        -d "{\"service\":\"bruh_bambu\",\"config\":{\"panel_port\":${BAMBU_PANEL_PORT}}}" \
        "http://supervisor/discovery" 2>/dev/null) || true
    case "${code}" in
        200|201|202) bashio::log.info "Announced bruh_bambu to the Supervisor" ;;
        *) bashio::log.debug "Discovery announce returned HTTP ${code} (non-fatal)" ;;
    esac
}

# Keep one command running: started again two seconds after it exits. The
# X server, the window manager and the VNC server are each one of these,
# because any of them dying would otherwise leave a black panel until the
# whole add-on restarted. bashio runs this script with errexit and a subshell
# inherits it, so it is off in here: a loop that ends on the first crash is
# no supervisor.
keep_running() {
    local name=$1; shift
    local log="/data/logs/${name}.log" code
    (
        set +e
        while true; do
            # Its last megabyte is kept, or a log only ever grows.
            if [ "$(stat -c %s "${log}" 2>/dev/null || echo 0)" -gt 1048576 ]; then
                tail -c 1048576 "${log}" > "${log}.tmp" && mv -f "${log}.tmp" "${log}"
            fi
            as_bambu "$@" >> "${log}" 2>&1
            code=$?
            echo "[$(date '+%H:%M:%S')] ${name} exited (${code}); starting it again" \
                >> "${log}"
            sleep 2
        done
    ) &
}

# The virtual screen. Xvfb with GLX so Mesa can give Bambu Studio its
# OpenGL in software; -nolisten tcp because nothing outside this container
# draws on it. x11vnc listens on LOOPBACK only — the panel's websocket
# bridge is the one way to it, and that is behind ingress.
start_screen() {
    bashio::log.info "Starting the virtual screen (${SCREEN_RESOLUTION})"
    rm -f /tmp/.X1-lock /tmp/.X11-unix/X1
    mkdir -p /tmp/.X11-unix && chmod 1777 /tmp/.X11-unix
    keep_running xvfb Xvfb :1 -screen 0 "${SCREEN_RESOLUTION}x24" \
        +extension GLX +render -noreset -nolisten tcp
    local i
    for i in $(seq 1 50); do
        [ -e /tmp/.X11-unix/X1 ] && break
        sleep 0.2
    done
    keep_running openbox openbox --config-file /data/home/.config/openbox/rc.xml
    keep_running x11vnc x11vnc -display :1 -localhost -rfbport "${BAMBU_VNC_PORT}" \
        -forever -shared -nopw -quiet -noxdamage -noxrecord -noxfixes
}

start_ha_bridge() {
    [ "${ENABLE_HA_INTEGRATION}" = "true" ] || return 0
    bashio::log.info "Starting HA file-IPC bridge"
    keep_running ha-bridge python3 -u "${BAMBU_HOME}/integrations/ha-bridge.py"
}

# bashio runs this script with errexit, and stopping the container often
# reaches the panel first: a `kill` that finds it gone is not an error. Ending
# the script on it, inside the trap, is what bash called an internal error.
graceful_shutdown() {
    trap '' TERM INT
    bashio::log.info "Shutdown signal received; stopping BRUH Bambu Studio"
    if [ -n "${PANEL_PID}" ]; then
        kill -TERM "${PANEL_PID}" 2>/dev/null || true
        # Time to finish what it is writing, well inside the ten seconds the
        # Supervisor gives the container.
        for _ in {1..30}; do
            kill -0 "${PANEL_PID}" 2>/dev/null || break
            sleep 0.2
        done
    fi
    exit 0
}

# The panel: the ingress target, the printers' one owner, and the process
# that downloads Bambu Studio and keeps it running. The Supervisor's watchdog
# polls /api/health on this port. Not through as_bambu: `&` on a function is a
# shell of its own, and the TERM above would stop that shell, not the panel.
start_panel() {
    bashio::log.info "Starting the panel on 0.0.0.0:${BAMBU_PANEL_PORT}"
    "${AS_BAMBU[@]}" python3 -u "${PANEL_DIR}/server.py" &
    PANEL_PID=$!
}

main() {
    resolve_addon_version
    bashio::log.info "================================================================"
    bashio::log.info " BRUH Bambu Studio v${ADDON_VERSION} starting (experimental)"
    bashio::log.info "================================================================"
    trap graceful_shutdown TERM INT
    load_config
    prepare_filesystem
    sweep_scratch
    deploy_custom_integration
    install_cards
    keep_cards_current
    start_screen
    start_ha_bridge
    announce_when_findable announce_ha_discovery
    start_panel
}

main "$@"

# `wait` rather than `exec` so the trap still fires, and here rather than in a
# function: bash loses its place when a trap ends the script from inside one.
PANEL_STATUS=0
wait "${PANEL_PID}" || PANEL_STATUS=$?
[ "${PANEL_STATUS}" -eq 0 ] || bashio::log.error "Panel exited with status ${PANEL_STATUS}"
exit "${PANEL_STATUS}"
