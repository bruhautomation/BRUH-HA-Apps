#!/usr/bin/with-contenv bashio
# ============================================================================
# BRUH Minecraft - startup orchestrator
# ----------------------------------------------------------------------------
# 1.  Validates the EULA
# 2.  Ensures persistent layout + permissions
# 3.  Renders server.properties + eula.txt + ops.json from add-on options
# 4.  Downloads / updates the selected server jar (paper / purpur / vanilla ...)
# 5.  Installs declared plugins
# 6.  Starts the ingress panel (aiohttp) in the background
# 7.  Starts the backup watcher in the background
# 8.  Starts the stats collector in the background
# 9.  Launches the Minecraft JVM in the foreground with auto-restart on crash
# ============================================================================

set -o pipefail

# ----------------------------------------------------------------------------
# Locations (aligned with Dockerfile ENV)
#
# 1.3.0 introduced switchable server profiles. Each profile lives under
# /config/minecraft-worlds/<name>/ with its own world, plugins, config,
# and backups. /config/minecraft is a symlink to the active profile's
# world dir so old scripts / docs keep working unchanged.
#
# /config/minecraft-backups stays a REGULAR directory that contains per-
# profile children (<name>/git/, <name>/archives/). Until 1.5.5 the code
# tried to also make /config/minecraft-backups a symlink to its own
# <active>/ child, but a symlink that points at its own descendant is a
# circular loop the kernel refuses to follow — so the install-time
# `ln -s` failed and every subsequent boot logged
# "/config/minecraft-backups is not a symlink but should be after
# migration. Refusing to overwrite." (harmless but alarming) AND, more
# importantly, downstream consumers reading MC_BACKUP_DIR still pointed
# at the parent dir, so the panel's Backups tab and backup.sh both came
# up empty even though snapshots were piling up under <active>/git/.
#
# 1.5.6 fixes this by:
#   - Only creating the /config/minecraft symlink (which is well-defined).
#   - Re-exporting MC_BACKUP_DIR to the active profile's backup dir
#     (`<MC_BACKUPS_ROOT>/<active>/`) inside ensure_worlds_layout so the
#     panel + backup scripts find git/ and archives/ in the right place.
# See scripts/world-manager.sh for the CRUD CLI.
# ----------------------------------------------------------------------------
MC_WORLDS_DIR="/config/minecraft-worlds"
MC_BACKUPS_ROOT="/config/minecraft-backups"
MC_SERVER_DIR="/config/minecraft"
# MC_BACKUP_DIR is re-pointed at the active profile's backup dir inside
# ensure_worlds_layout. The default here keeps things sane for any
# helper invoked before the layout step (none currently).
MC_BACKUP_DIR="/config/minecraft-backups"
MC_PANEL_STATE="/data/panel"
MC_LOG_FIFO="/tmp/mc-console.fifo"
MC_INPUT_FIFO="/tmp/mc-stdin.fifo"
MC_CONSOLE_LOG="${MC_PANEL_STATE}/console.log"
MC_STATS_FILE="${MC_PANEL_STATE}/stats.json"
MC_STATE_FILE="${MC_PANEL_STATE}/state.json"
SERVER_CACHE="/data/server-cache"
SCRIPTS_DIR="/opt/bruh-mc/scripts"
PANEL_DIR="/opt/bruh-mc/panel"
INTEGRATIONS_DIR="/opt/bruh-mc/integrations"

export MC_SERVER_DIR MC_BACKUP_DIR MC_WORLDS_DIR MC_BACKUPS_ROOT \
       MC_PANEL_STATE MC_LOG_FIFO MC_INPUT_FIFO \
       MC_CONSOLE_LOG MC_STATS_FILE MC_STATE_FILE SERVER_CACHE

# ----------------------------------------------------------------------------
# Read add-on configuration once and export to the environment for child procs
# ----------------------------------------------------------------------------
load_config() {
    bashio::log.info "Loading add-on configuration"

    ACTIVE_WORLD=$(bashio::config 'active_world' 'default')
    # Sanitize to [A-Za-z0-9_-]{1,32}; fall back to "default" if invalid.
    if ! printf '%s' "${ACTIVE_WORLD}" | grep -Eq '^[A-Za-z0-9_-]{1,32}$'; then
        bashio::log.warning "active_world '${ACTIVE_WORLD}' is invalid — falling back to 'default'"
        ACTIVE_WORLD="default"
    fi
    export ACTIVE_WORLD

    # Gameplay/world settings are NO LONGER add-on options — they live in each
    # world's server.properties and are edited from the panel. Only
    # install/container-level options are read here.
    EULA=$(bashio::config 'eula' 'false')
    SERVER_TYPE=$(bashio::config 'server_type' 'paper')
    MINECRAFT_VERSION=$(bashio::config 'minecraft_version' 'LATEST')
    MEMORY_MB=$(bashio::config 'memory_mb' '2048')
    USE_AIKAR_FLAGS=$(bashio::config 'use_aikar_flags' 'true')
    RCON_PASSWORD_CFG=$(bashio::config 'rcon_password' '')
    AUTO_UPDATE_SERVER=$(bashio::config 'auto_update_server' 'true')
    AUTO_BACKUP=$(bashio::config 'auto_backup' 'true')
    BACKUP_INTERVAL_MINUTES=$(bashio::config 'backup_interval_minutes' '60')
    BACKUP_KEEP_COUNT=$(bashio::config 'backup_keep_count' '48')
    BACKUP_USE_GIT=$(bashio::config 'backup_use_git' 'true')
    AUTO_RESTART_ON_CRASH=$(bashio::config 'auto_restart_on_crash' 'true')
    AUTO_RESTART_SCHEDULE=$(bashio::config 'auto_restart_schedule' '')
    ENABLE_HA_INTEGRATION=$(bashio::config 'enable_ha_integration' 'true')
    ANNOUNCE_HA_EVENTS=$(bashio::config 'announce_ha_events' 'true')
    ENABLE_BEDROCK_SUPPORT=$(bashio::config 'enable_bedrock_support' 'true')
    # BRUH_-prefixed on purpose: Geyser reads every GEYSER_* variable in
    # the server's environment as a config override, and warned "does not
    # match any config option" about these two on every start (#591). They
    # reach Geyser through its config.yml (install-bedrock-support.sh).
    BRUH_GEYSER_AUTH_TYPE=$(bashio::config 'geyser_auth_type' 'auto')
    BRUH_GEYSER_MTU=$(bashio::config 'geyser_mtu' '1400')
    AUTO_KICK_GHOST_SESSIONS=$(bashio::config 'auto_kick_ghost_sessions' 'true')
    AUTO_QUARANTINE_DUPLICATES=$(bashio::config 'auto_quarantine_duplicates' 'true')
    EXTRA_JVM_ARGS=$(bashio::config 'extra_jvm_args' '')
    LOG_LEVEL=$(bashio::config 'log_level' 'info')

    # Popular-plugin checkboxes (1.4.0). Each `install_<name>` add-on option
    # becomes an `INSTALL_<NAME>` env var consumed by scripts/popular-plugins.sh.
    # Keep this list in sync with PLUGIN_SLUGS in popular-plugins.sh AND
    # the schema entries in config.yaml.
    #
    # `viaversion` and `viabackwards` default to `true` (1.5.2) — they're
    # the protocol bridges that hide the gap between a fresh Mojang
    # release and the matching Paper build (otherwise: "Outdated server!"
    # / "This server does not support Java Edition X.Y").
    for popular in essentialsx essentialsx_chat luckperms worldedit \
                   coreprotect griefprevention mcmmo \
                   chestsort veinminer spark; do
        var="INSTALL_$(echo "${popular}" | tr '[:lower:]' '[:upper:]')"
        # shellcheck disable=SC2034
        printf -v "${var}" '%s' "$(bashio::config "install_${popular}" 'false')"
        export "${var?}"
    done
    for popular in viaversion viabackwards; do
        var="INSTALL_$(echo "${popular}" | tr '[:lower:]' '[:upper:]')"
        # shellcheck disable=SC2034
        printf -v "${var}" '%s' "$(bashio::config "install_${popular}" 'true')"
        export "${var?}"
    done

    # Apply log level so bashio::log.debug / bashio::log.trace actually render
    case "${LOG_LEVEL}" in
        trace)   export BASHIO_LOG_LEVEL=8 ;;
        debug)   export BASHIO_LOG_LEVEL=7 ;;
        info)    export BASHIO_LOG_LEVEL=5 ;;
        notice)  export BASHIO_LOG_LEVEL=4 ;;
        warning) export BASHIO_LOG_LEVEL=3 ;;
        error)   export BASHIO_LOG_LEVEL=2 ;;
        fatal)   export BASHIO_LOG_LEVEL=1 ;;
    esac

    # NOTE: RCON password is resolved in ensure_rcon_password() AFTER
    # prepare_filesystem has created ${MC_PANEL_STATE}. Doing IO here would
    # fail on first boot (directory doesn't exist yet) and bashio's implicit
    # `set -e` kills the script silently, causing an s6 crash-restart loop.
    RCON_PASSWORD=""

    export EULA SERVER_TYPE MINECRAFT_VERSION \
           MEMORY_MB USE_AIKAR_FLAGS \
           RCON_PASSWORD RCON_PASSWORD_CFG \
           AUTO_UPDATE_SERVER AUTO_BACKUP \
           BACKUP_INTERVAL_MINUTES BACKUP_KEEP_COUNT BACKUP_USE_GIT \
           AUTO_RESTART_ON_CRASH AUTO_RESTART_SCHEDULE ENABLE_HA_INTEGRATION \
           ANNOUNCE_HA_EVENTS ENABLE_BEDROCK_SUPPORT BRUH_GEYSER_AUTH_TYPE \
           BRUH_GEYSER_MTU AUTO_KICK_GHOST_SESSIONS \
           AUTO_QUARANTINE_DUPLICATES \
           EXTRA_JVM_ARGS LOG_LEVEL

    # HA integration — SUPERVISOR_TOKEN is injected by the Supervisor.
    # Default to empty so `set -u` doesn't abort if the runtime hasn't set it.
    export HA_TOKEN="${SUPERVISOR_TOKEN:-}"
    export HA_BASE_URL="http://supervisor/core/api"
    export SUPERVISOR_API_URL="http://supervisor"

    # This app's own slug, with its repository's prefix: the device page's link.
    if [ -z "${ADDON_SLUG:-}" ]; then
        ADDON_SLUG=$(curl -s --max-time 5 -H "Authorization: Bearer ${HA_TOKEN}" \
            "${SUPERVISOR_API_URL}/addons/self/info" | jq -r '.data.slug // empty' 2>/dev/null) || ADDON_SLUG=""
        export ADDON_SLUG
    fi

    bashio::log.debug "Config loaded: type=${SERVER_TYPE} version=${MINECRAFT_VERSION} memory=${MEMORY_MB}MB"
}

# ----------------------------------------------------------------------------
# Resolve the RCON password *after* the panel state dir exists
# ----------------------------------------------------------------------------
ensure_rcon_password() {
    local secret_file="${MC_PANEL_STATE}/rcon.secret"

    if [ -n "${RCON_PASSWORD_CFG}" ] && [ "${RCON_PASSWORD_CFG}" != "null" ]; then
        # User supplied an explicit password — persist it
        RCON_PASSWORD="${RCON_PASSWORD_CFG}"
        printf '%s' "${RCON_PASSWORD}" > "${secret_file}"
    elif [ -s "${secret_file}" ]; then
        # Reuse the previously-generated secret
        RCON_PASSWORD=$(cat "${secret_file}")
    else
        # Generate a fresh 32-char random password
        RCON_PASSWORD=$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 32 || true)
        if [ -z "${RCON_PASSWORD}" ]; then
            # Extremely unlikely fallback — still deterministic-enough for RCON
            RCON_PASSWORD=$(date +%s%N | sha256sum | head -c 32)
        fi
        printf '%s' "${RCON_PASSWORD}" > "${secret_file}"
    fi

    chmod 600 "${secret_file}" || true
    chown minecraft:minecraft "${secret_file}" 2>/dev/null || true
    export RCON_PASSWORD
    bashio::log.info "RCON password resolved (${#RCON_PASSWORD} chars)"
}

# ----------------------------------------------------------------------------
# Ensure switchable-world layout under /config/minecraft-worlds/<name>/ and
# point /config/minecraft at the active profile.
#
# Migration (1.3.0): existing users have a real /config/minecraft/ directory
# that predates the profile system. On first boot we:
#   1. mkdir -p /config/minecraft-worlds
#   2. If /config/minecraft/ is a plain directory (not a symlink), move
#      it to /config/minecraft-worlds/${ACTIVE_WORLD}/ wholesale.
#   3. Same for /config/minecraft-backups/{git,archives} -> the active
#      profile's <name>/git + <name>/archives subdirs.
#   4. Create the /config/minecraft symlink pointing at the active profile.
#
# Subsequent boots: just ensure the symlink exists and points at the current
# active profile. Switching worlds is a matter of updating the `active_world`
# add-on option + restarting; this function handles the relinking.
#
# NOTE: /config/minecraft-backups is intentionally NOT a symlink. It is the
# parent directory that holds every per-profile backup tree as a
# subdirectory; a symlink pointing inside its own tree is circular and the
# kernel refuses to follow it. Downstream consumers (panel/server.py and
# scripts/backup.sh) read MC_BACKUP_DIR from the env, which this function
# re-exports to the active profile's `<name>/` so they look at the right
# git/ and archives/ subdirs.
# ----------------------------------------------------------------------------
ensure_worlds_layout() {
    mkdir -p "${MC_WORLDS_DIR}" "${MC_BACKUPS_ROOT}"

    local active="${ACTIVE_WORLD:-default}"
    local world_dir="${MC_WORLDS_DIR}/${active}"
    local backup_dir="${MC_BACKUPS_ROOT}/${active}"

    # --- Migration: legacy /config/minecraft/ is a real directory -----------
    if [ -d "/config/minecraft" ] && [ ! -L "/config/minecraft" ]; then
        bashio::log.notice "Migrating legacy /config/minecraft -> ${MC_WORLDS_DIR}/${active}"
        if [ -e "${world_dir}" ]; then
            bashio::log.warning "${world_dir} already exists; not overwriting. Please inspect manually."
        else
            mv "/config/minecraft" "${world_dir}"
        fi
    fi

    # --- Migration: legacy /config/minecraft-backups/ with no profile dir ---
    # Detect the old shape (direct git/ and archives/ children) and flatten
    # it into the active profile.
    if [ -d "${MC_BACKUPS_ROOT}" ] && [ ! -L "${MC_BACKUPS_ROOT}" ]; then
        if [ -d "${MC_BACKUPS_ROOT}/git" ] || [ -d "${MC_BACKUPS_ROOT}/archives" ]; then
            bashio::log.notice "Migrating legacy ${MC_BACKUPS_ROOT}/{git,archives} -> ${backup_dir}/"
            mkdir -p "${backup_dir}"
            for sub in git archives; do
                if [ -d "${MC_BACKUPS_ROOT}/${sub}" ] && [ ! -e "${backup_dir}/${sub}" ]; then
                    mv "${MC_BACKUPS_ROOT}/${sub}" "${backup_dir}/${sub}"
                fi
            done
        fi
    fi

    # Make sure the active profile's dirs exist
    mkdir -p "${world_dir}" "${backup_dir}"

    # --- /config/minecraft symlink → active world dir ----------------------
    # /config/minecraft-backups stays a real directory holding all profiles
    # (see the function header for why a symlink there can't work).
    if [ -L "/config/minecraft" ]; then
        local current
        current=$(readlink "/config/minecraft")
        if [ "${current}" != "${world_dir}" ]; then
            bashio::log.info "Relinking /config/minecraft -> ${world_dir} (was ${current})"
            rm -f "/config/minecraft"
            ln -s "${world_dir}" "/config/minecraft"
        fi
    elif [ -e "/config/minecraft" ]; then
        bashio::log.error "/config/minecraft is not a symlink but should be after migration. Refusing to overwrite."
    else
        ln -s "${world_dir}" "/config/minecraft"
        bashio::log.info "Linked /config/minecraft -> ${world_dir}"
    fi

    # Re-point MC_BACKUP_DIR at the active profile's backup dir so that
    # the panel + backup.sh look for git/ and archives/ under the right
    # subdirectory. Without this, both came up empty even though
    # snapshots were piling up correctly under <active>/.
    MC_BACKUP_DIR="${backup_dir}"
    export MC_BACKUP_DIR

    chown -R minecraft:minecraft "${MC_WORLDS_DIR}" "${MC_BACKUPS_ROOT}" 2>/dev/null || true
    bashio::log.info "Active world: ${active}  (dir: ${world_dir})"
}

# ----------------------------------------------------------------------------
# A restore the end of the last run cut off (a power cut, a kill) leaves its
# working folder in the world. While `old` is in it the folders were not all
# swapped: what is in `old` goes back, and what came from the snapshot goes.
# An empty one is a dimension the world did not have. Run before anything
# makes a new folder of that name.
# ----------------------------------------------------------------------------
finish_cut_off_restore() {
    local stage folder name
    for stage in "${MC_SERVER_DIR}"/.restore-*/; do
        [ -d "${stage}" ] || continue
        for folder in "${stage}old"/*/; do
            [ -d "${folder}" ] || continue
            name=$(basename "${folder}")
            if [ -e "${MC_SERVER_DIR}/${name}" ]; then
                if ! mkdir -p "${stage}undone" || ! mv "${MC_SERVER_DIR}/${name}" "${stage}undone/"; then
                    bashio::log.error "A restore was cut off, and '${name}' could not be moved out of the way; what it was is in ${stage}old"
                    continue 2
                fi
            fi
            rmdir "${folder}" 2>/dev/null && continue
            if ! mv "${folder}" "${MC_SERVER_DIR}/${name}"; then
                bashio::log.error "A restore was cut off, and '${name}' could not be moved back from ${stage}old"
                continue 2
            fi
            bashio::log.warning "A restore was cut off: '${name}' is back as it was before it"
        done
        # Plugin settings, scripts and the panel's own files, laid out as here.
        if [ -d "${stage}old" ] && [ -f "${stage}added" ]; then
            while IFS= read -r -d '' name; do
                rm -f "${MC_SERVER_DIR:?}/${name}"
            done < "${stage}added"
            if [ -d "${stage}old_files" ] && ! cp -a "${stage}old_files/." "${MC_SERVER_DIR}/"; then
                bashio::log.error "A restore was cut off, and the settings it had changed could not be put back; what they were is in ${stage}old_files"
                continue
            fi
            bashio::log.warning "A restore was cut off: the plugin settings and scripts are back as they were before it"
        fi
        bashio::log.info "Removing the working folder of a restore that was cut off"
        rm -rf "${stage}" || bashio::log.warning "Could not remove ${stage}"
    done
}

# ----------------------------------------------------------------------------
# Ensure directory layout + correct ownership for the 'minecraft' user
# ----------------------------------------------------------------------------
prepare_filesystem() {
    bashio::log.info "Preparing server filesystem"

    mkdir -p \
        "${MC_SERVER_DIR}" \
        "${MC_SERVER_DIR}/plugins" \
        "${MC_SERVER_DIR}/mods" \
        "${MC_SERVER_DIR}/world" \
        "${MC_BACKUP_DIR}" \
        "${MC_PANEL_STATE}" \
        "${SERVER_CACHE}"

    : > "${MC_CONSOLE_LOG}"

    # /data outlives the container: a stop, a hold or a launcher's pid left by
    # the last run says nothing about this one. Before the panel starts, which
    # writes the first two.
    rm -f "${MC_PANEL_STATE}/no_restart" "${MC_PANEL_STATE}/hold_restart" "${MC_PANEL_STATE}/launcher.pid"

    # Ensure FIFOs used for console streaming exist and are owned by minecraft
    [ -p "${MC_LOG_FIFO}" ]   || mkfifo -m 0660 "${MC_LOG_FIFO}"   2>/dev/null || true
    [ -p "${MC_INPUT_FIFO}" ] || mkfifo -m 0660 "${MC_INPUT_FIFO}" 2>/dev/null || true

    chown -R minecraft:minecraft \
        "${MC_SERVER_DIR}" \
        "${MC_BACKUP_DIR}" \
        "${MC_PANEL_STATE}" \
        "${SERVER_CACHE}" \
        "${MC_LOG_FIFO}" \
        "${MC_INPUT_FIFO}" 2>/dev/null || true

    # eula.txt lives in the server dir; we render it from config every boot
    printf 'eula=%s\n' "${EULA}" > "${MC_SERVER_DIR}/eula.txt"
}

# ----------------------------------------------------------------------------
# Write state.json so the panel can know current config without re-reading bashio
# ----------------------------------------------------------------------------
write_state() {
    local status="$1"
    # Gameplay display fields (motd/difficulty/gamemode/...) are now per-world,
    # so we read them from the ACTIVE world's server.properties rather than
    # from add-on options. server.properties has already been rendered by
    # render_server_properties before this runs. The HA difficulty/gamemode/
    # motd sensors read these from state.json, so they now reflect whatever
    # world is live.
    python3 - <<PY
import json, os, time

def read_props(path):
    props = {}
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, _, v = line.partition("=")
                props[k.strip()] = v
    except OSError:
        pass
    return props

props = read_props(os.path.join("${MC_SERVER_DIR}", "server.properties"))

def as_int(v, default):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default

# The version of the jar that is there; the option may only say LATEST.
try:
    with open(os.path.join("${MC_SERVER_DIR}", ".server-meta.json")) as f:
        version = str(json.load(f)["version"])
except (OSError, ValueError, KeyError, TypeError):
    version = os.environ["MINECRAFT_VERSION"]

state = {
    "status": "${status}",
    "slug": os.environ.get("ADDON_SLUG", ""),
    "active_world": os.environ.get("ACTIVE_WORLD", ""),
    "server_type": os.environ["SERVER_TYPE"],
    "minecraft_version": version,
    "memory_mb": int(os.environ["MEMORY_MB"]),
    "motd": props.get("motd", ""),
    "max_players": as_int(props.get("max-players"), 20),
    "difficulty": props.get("difficulty", "normal"),
    "gamemode": props.get("gamemode", "survival"),
    "hardcore": props.get("hardcore", "false") == "true",
    "online_mode": props.get("online-mode", "true") == "true",
    "rcon_port": 25575,
    "mc_port": 25565,
    "started_at": int(time.time()),
}
with open("${MC_STATE_FILE}.new", "w") as f:
    json.dump(state, f, indent=2)
os.replace("${MC_STATE_FILE}.new", "${MC_STATE_FILE}")
PY
}

# ----------------------------------------------------------------------------
# Download / update the server jar. Writes ${MC_SERVER_DIR}/server.jar
# ----------------------------------------------------------------------------
download_server_jar() {
    bashio::log.info "Resolving ${SERVER_TYPE} jar for Minecraft version '${MINECRAFT_VERSION}'"

    if "${SCRIPTS_DIR}/download-server.sh"; then
        bashio::log.info "Server jar ready: ${MC_SERVER_DIR}/server.jar"
    elif [ -s "${MC_SERVER_DIR}/server.jar" ]; then
        # A transient failure must not stop an add-on that has a working jar
        # (#575). The retry is the next start: it asks again every time.
        bashio::log.warning "Could not check for or download a new server jar; starting the jar that is already installed. The update is tried again at the next start."
    else
        bashio::log.error "Failed to download server jar, and no server jar is installed, so the server cannot start"
        return 1
    fi
}

# ----------------------------------------------------------------------------
# Render server.properties from current config
# ----------------------------------------------------------------------------
render_server_properties() {
    bashio::log.info "Rendering server.properties"
    "${SCRIPTS_DIR}/setup-server-properties.sh"
}

# ----------------------------------------------------------------------------
# Install any plugins declared in options.plugins (Paper / Purpur only).
#
# Robustness: individual plugin download failures (bad URL, 404, timeout,
# GitHub rate-limit) MUST NOT bring the whole add-on down. Before 1.2.5,
# install-plugin.sh exited 1 on failure and bashio's implicit `set -e`
# killed run.sh mid-startup — users saw the add-on exit silently right
# after "Installing configured plugins" with no Minecraft server launch.
# Now we isolate the pipeline in a subshell and swallow per-plugin
# failures with a loud warning so the server still comes up.
# ----------------------------------------------------------------------------
install_plugins() {
    if bashio::config.is_empty 'plugins'; then
        bashio::log.debug "No plugins declared"
        return 0
    fi

    case "${SERVER_TYPE}" in
        paper|purpur|folia)
            bashio::log.info "Installing configured plugins"
            (
                # Intentionally disable pipefail here so a single failing
                # plugin can't abort the add-on. Each plugin result is
                # logged individually below.
                set +o pipefail
                local failures=0
                # bashio prints the entries of a list one after the other, not
                # as an array: a `.[]` here walked through the fields of each
                # entry, took its `name` for a second address and never used it
                # as the name.
                # The list goes in at the end of the loop: a pipe into `while`
                # counts the failures in a shell of its own.
                while IFS= read -r plugin; do
                    local url name entry_type
                    entry_type=$(echo "${plugin}" | jq -r 'type')
                    if [ "${entry_type}" = "string" ]; then
                        url=$(echo "${plugin}" | jq -r '.')
                        name=""
                    else
                        url=$(echo "${plugin}" | jq -r '.url // empty')
                        name=$(echo "${plugin}" | jq -r '.name // empty')
                    fi
                    if [ -z "${url}" ] || [ "${url}" = "null" ]; then
                        bashio::log.warning "Skipping plugin entry with empty URL"
                        continue
                    fi
                    # A name that cannot be a file name was only ever a label.
                    if [ -n "${name}" ] && { [[ ! "${name}" =~ ^[A-Za-z0-9_-][A-Za-z0-9._-]*$ ]] || [[ "${name}" == *..* ]]; }; then
                        bashio::log.warning "Plugin name '${name}' cannot be a file name (letters, digits, dots, dashes and underscores); using the one from the address"
                        name=""
                    fi
                    bashio::log.info "Plugin: ${name:-<derived from url>} -> ${url}"
                    if ! "${SCRIPTS_DIR}/install-plugin.sh" "${url}" "${name}"; then
                        bashio::log.warning "Plugin install failed for ${url} — continuing"
                        failures=$((failures + 1))
                    fi
                done < <(bashio::config 'plugins' | jq -c 'if type == "array" then .[] else . end')
                if [ "${failures:-0}" -gt 0 ]; then
                    bashio::log.warning "${failures} plugin(s) failed; see logs above. Server will start anyway."
                fi
            ) || bashio::log.warning "Plugin install loop returned non-zero; continuing"
            ;;
        *)
            bashio::log.warning "server_type=${SERVER_TYPE} does not support Bukkit plugins; skipping"
            ;;
    esac
    return 0
}

# ----------------------------------------------------------------------------
# Install curated popular plugins (1.4.0).
#
# The `install_<name>: true` add-on options drive scripts/popular-plugins.sh,
# which resolves each enabled plugin's latest Paper-compatible jar via the
# Modrinth API and installs through install-plugin.sh. Same per-plugin
# isolation: a single failure logs a warning and the boot continues.
#
# Skipped on Fabric/Forge/Vanilla because the curated set is Bukkit-API
# (Paper / Purpur / Folia). Mods for those platforms still go in mods/
# manually or via the Dockerfile.
# ----------------------------------------------------------------------------
install_popular_plugins() {
    case "${SERVER_TYPE}" in
        paper|purpur|folia) ;;
        *)
            bashio::log.debug "server_type=${SERVER_TYPE} doesn't support Bukkit plugins; skipping popular plugins"
            return 0
            ;;
    esac
    bashio::log.info "Resolving any enabled popular plugins"
    PLUGIN_LIST="$(bashio::config 'plugins')" "${SCRIPTS_DIR}/popular-plugins.sh" \
        || bashio::log.warning "popular-plugins.sh returned non-zero (continuing)"
    return 0
}

# ----------------------------------------------------------------------------
# Auto-install Geyser + Floodgate so Bedrock clients (iOS/Android/consoles)
# can connect. See scripts/install-bedrock-support.sh for the implementation.
# ----------------------------------------------------------------------------
# What install-bedrock-support.sh works from.
bedrock_settings() {
    printf '%s|%s|%s\n' "${ENABLE_BEDROCK_SUPPORT}" "${BRUH_GEYSER_AUTH_TYPE}" "${BRUH_GEYSER_MTU}"
    grep -E '^(online-mode|motd)=' "${MC_SERVER_DIR}/server.properties" 2>/dev/null || true
}

# Whether the last run of it left Geyser or Floodgate out because it could not
# be fetched (note-check.py). Tried again at a restart of the server alone too:
# tablets, phones and consoles cannot join until it is there.
bedrock_missing() {
    jq -e 'any(.[]; .result == "missing")' "${MC_SERVER_DIR}/.bruh-checks.json" >/dev/null 2>&1
}

install_bedrock_support() {
    if [ "${ENABLE_BEDROCK_SUPPORT}" != "true" ]; then
        PLUGIN_LIST="$(bashio::config 'plugins' 2>/dev/null || true)" \
            "${SCRIPTS_DIR}/install-bedrock-support.sh" --remove \
            || bashio::log.warning "Could not remove the Bedrock support of an earlier start (continuing)"
        return 0
    fi
    bashio::log.info "Installing Bedrock support (Geyser + Floodgate)"
    "${SCRIPTS_DIR}/install-bedrock-support.sh" \
        || bashio::log.warning "Bedrock support install had errors (continuing)"
}

# ----------------------------------------------------------------------------
# BRUH Sight: the add-on's own plugin, which answers the panel from the
# running server — where everybody is and what they are looking at, and the
# blocks as they are now rather than as last saved. Copied on every start
# (so an update reaches the server); without it (vanilla, Fabric, Forge,
# Folia) the panel reads RCON and the saved region files as before.
# ----------------------------------------------------------------------------
install_sight() {
    local jar="/opt/bruh-mc/sight/BruhSight.jar"
    case "${SERVER_TYPE}" in
        paper|purpur) ;;
        *)
            bashio::log.info "server_type=${SERVER_TYPE}: no live view (BRUH Sight needs Paper or Purpur); the companion reads the saved world"
            return 0
            ;;
    esac
    if [ ! -s "${jar}" ]; then
        bashio::log.warning "BRUH Sight is missing from this image; the companion reads the saved world"
        return 0
    fi
    mkdir -p "${MC_SERVER_DIR}/plugins"
    if cp -f "${jar}" "${MC_SERVER_DIR}/plugins/BruhSight.jar"; then
        chown minecraft:minecraft "${MC_SERVER_DIR}/plugins/BruhSight.jar" 2>/dev/null || true
        # A copy turned off in the panel, before it stopped offering that.
        rm -f "${MC_SERVER_DIR}/plugins/BruhSight.jar.disabled"
        bashio::log.info "BRUH Sight installed: the companion sees the live world"
    else
        bashio::log.warning "Could not copy BRUH Sight into plugins/ (continuing)"
    fi
    return 0
}

# ----------------------------------------------------------------------------
# Quarantine duplicate plugin jars so Paper doesn't log "Ambiguous plugin
# name" / "Could not load" errors on every boot. Runs AFTER plugin
# installs so we never quarantine a freshly-downloaded jar — the new
# stable version always wins over a stale -pre / -snapshot copy.
# ----------------------------------------------------------------------------
cleanup_duplicate_plugins() {
    if [ "${AUTO_QUARANTINE_DUPLICATES}" != "true" ]; then
        bashio::log.debug "Duplicate-plugin quarantine disabled; skipping"
        return 0
    fi
    PLUGINS_DIR="${MC_SERVER_DIR}/plugins" \
        SERVER_META="${MC_SERVER_DIR}/.server-meta.json" \
        python3 "${SCRIPTS_DIR}/cleanup-plugins.py" \
        || bashio::log.warning "cleanup-plugins.py returned non-zero (continuing)"
    return 0
}

# ----------------------------------------------------------------------------
# Background helpers — started before the JVM so the panel is reachable ASAP
# ----------------------------------------------------------------------------
start_ingress_panel() {
    bashio::log.info "Starting ingress panel on 0.0.0.0:8099"
    (
        cd "${PANEL_DIR}" || exit 1
        exec su-exec minecraft python3 -u "${PANEL_DIR}/server.py"
    ) >> "${MC_PANEL_STATE}/panel.log" 2>&1 &
    echo $! > "${MC_PANEL_STATE}/panel.pid"
}

start_backup_watcher() {
    if [ "${AUTO_BACKUP}" != "true" ]; then
        bashio::log.info "Auto-backup disabled"
        return 0
    fi
    bashio::log.info "Starting backup watcher (interval=${BACKUP_INTERVAL_MINUTES}m)"
    (
        exec su-exec minecraft "${SCRIPTS_DIR}/backup-watcher.sh"
    ) >> "${MC_PANEL_STATE}/backup.log" 2>&1 &
    echo $! > "${MC_PANEL_STATE}/backup.pid"
}

start_stats_collector() {
    bashio::log.info "Starting stats collector (RCON -> HA)"
    (
        exec su-exec minecraft python3 -u "${SCRIPTS_DIR}/stats-collector.py"
    ) >> "${MC_PANEL_STATE}/stats.log" 2>&1 &
    echo $! > "${MC_PANEL_STATE}/stats.pid"
}

start_ghost_watcher() {
    # Auto-kick ghost sessions so iOS Bedrock retries don't get stuck on
    # "You are already connected to this server!" See
    # scripts/ghost-session-watcher.py for the full rationale.
    if [ "${AUTO_KICK_GHOST_SESSIONS:-true}" != "true" ]; then
        bashio::log.info "auto_kick_ghost_sessions disabled; skipping watcher"
        return 0
    fi
    bashio::log.info "Starting ghost-session watcher (auto-kick duplicate-login rejects)"
    (
        exec su-exec minecraft python3 -u "${SCRIPTS_DIR}/ghost-session-watcher.py"
    ) >> "${MC_PANEL_STATE}/ghost-watcher.log" 2>&1 &
    echo $! > "${MC_PANEL_STATE}/ghost-watcher.pid"
}

start_restart_scheduler() {
    if [ -z "${AUTO_RESTART_SCHEDULE// /}" ]; then
        return 0
    fi
    bashio::log.info "Starting scheduled restarts (${AUTO_RESTART_SCHEDULE})"
    (
        exec su-exec minecraft python3 -u "${SCRIPTS_DIR}/restart-scheduler.py"
    ) >> "${MC_PANEL_STATE}/restart-scheduler.log" 2>&1 &
    echo $! > "${MC_PANEL_STATE}/restart-scheduler.pid"
}

start_ha_bridge() {
    if [ "${ENABLE_HA_INTEGRATION}" != "true" ]; then
        bashio::log.info "HA integration disabled; bridge not started"
        return 0
    fi
    bashio::log.info "Starting HA file-IPC bridge"
    mkdir -p /config/.bruh_minecraft/requests /config/.bruh_minecraft/responses
    chown -R minecraft:minecraft /config/.bruh_minecraft 2>/dev/null || true
    (
        exec su-exec minecraft python3 -u "/opt/bruh-mc/integrations/ha-bridge.py"
    ) >> "${MC_PANEL_STATE}/ha-bridge.log" 2>&1 &
    echo $! > "${MC_PANEL_STATE}/ha-bridge.pid"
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

# ----------------------------------------------------------------------------
# Deploy the companion HA custom integration to /config/custom_components
# Idempotent — copies only when the version or the code differs from what's installed.
# ----------------------------------------------------------------------------
deploy_custom_integration() {
    if [ "${ENABLE_HA_INTEGRATION}" != "true" ]; then
        bashio::log.info "HA integration disabled; skipping custom_components deploy"
        return 0
    fi

    local src="/opt/bruh-mc/custom_components/bruh_minecraft"
    local dst="/config/custom_components/bruh_minecraft"

    if [ ! -d "${src}" ]; then
        bashio::log.warning "Custom integration source missing: ${src}"
        return 0
    fi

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
        if [ "$(integration_restart_verdict "${src_fp}" "/config/.bruh_minecraft/integration.json")" = "needed" ]; then
            bashio::log.info "Deployed bruh_minecraft integration (${dst_ver} -> ${src_ver}); restart Home Assistant to load it"
        else
            bashio::log.info "Deployed bruh_minecraft integration (${dst_ver} -> ${src_ver}); Home Assistant already runs this code, so no restart is needed"
        fi
    else
        bashio::log.info "bruh_minecraft integration up-to-date (${src_ver})"
    fi
}

# ----------------------------------------------------------------------------
# The world card for Morph (custom:morph-minecraft-world): who is on and
# where, the world's time and weather, the feed and what the companion is
# building. Morph loads every file in /config/morph/cards by itself; the
# file is written only when it changed, because Morph reloads a card whose
# file moved. Nothing happens on a house without Morph.
# ----------------------------------------------------------------------------
install_world_card() {
    local src="/opt/bruh-mc/custom_components/bruh_minecraft/frontend/bruh-minecraft-world.js"
    local dst="/config/morph/cards/bruh-minecraft-world.js"
    [ -f "${src}" ] && [ -d /config/morph ] || return 0
    mkdir -p /config/morph/cards
    if ! cmp -s "${src}" "${dst}"; then
        cp -f "${src}" "${dst}"
        # Morph's own user edits these files; hand it over like the rest.
        chown --reference=/config/morph "${dst}" 2>/dev/null || true
        bashio::log.info "Morph world card at ${dst} (custom:morph-minecraft-world)"
    fi
}

# Pictures of the companion's finished builds, drawn by the panel from the world's
# region files and served by Home Assistant as /local/minecraft/<job>.png.
# The panel runs as `minecraft`, and /config/www is root's.
prepare_world_pictures() {
    mkdir -p /config/www/minecraft 2>/dev/null || return 0
    chown minecraft:minecraft /config/www/minecraft 2>/dev/null || true
}

# ----------------------------------------------------------------------------
# Announce the bruh_minecraft service to the Supervisor's /discovery endpoint.
# HA Core sees this and surfaces a one-click "Discovered: BRUH Minecraft"
# tile on Settings → Devices & Services. Already-configured instances are
# left alone; the Supervisor dedupes by service + uuid.
# ----------------------------------------------------------------------------
announce_ha_discovery() {
    if [ "${ENABLE_HA_INTEGRATION}" != "true" ]; then
        return 0
    fi
    if [ -z "${SUPERVISOR_TOKEN:-}" ]; then
        bashio::log.warning "SUPERVISOR_TOKEN not set; skipping discovery announcement"
        return 0
    fi

    local payload response http_code
    payload='{"service":"bruh_minecraft","config":{"host":"homeassistant.local","port":25565}}'
    response=$(curl -sS -o /tmp/discovery-response.json -w "%{http_code}" \
        -X POST \
        -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" \
        -H "Content-Type: application/json" \
        -d "${payload}" \
        "http://supervisor/discovery" 2>&1) || true

    http_code="${response: -3}"
    case "${http_code}" in
        200|201|202)
            bashio::log.info "Announced bruh_minecraft to Supervisor — HA should show a 1-click setup tile"
            ;;
        400)
            # Already announced — Supervisor returns 400 if the service is live
            bashio::log.debug "bruh_minecraft discovery already active (Supervisor returned 400)"
            ;;
        *)
            bashio::log.debug "Discovery announce returned HTTP ${http_code} (non-fatal)"
            ;;
    esac
    rm -f /tmp/discovery-response.json
}

# ----------------------------------------------------------------------------
# Clean shutdown — RCON-stop the server so worlds save cleanly
# ----------------------------------------------------------------------------
graceful_shutdown() {
    bashio::log.warning "Shutdown signal received; saving and stopping the server"

    # server-launcher.sh records its PID in launcher.pid (the launcher wrapper
    # script; the JVM is its child, stopped here over RCON). Earlier releases
    # looked for server.pid, which the launcher never writes — so this whole
    # block was dead and the world was never RCON-saved on a Supervisor stop,
    # risking an unclean shutdown. We deliberately do NOT touch the no_restart
    # flag: this trap ends in `exit 0`, which tears down run_server_loop with
    # us, so relaunch can't happen — and a lingering no_restart file would
    # wrongly suppress the next legitimate restart after the container starts.
    if [ -f "${MC_PANEL_STATE}/launcher.pid" ]; then
        local pid
        pid=$(cat "${MC_PANEL_STATE}/launcher.pid")
        if kill -0 "${pid}" 2>/dev/null; then
            # 100 s in all, inside config.yaml's `timeout: 120`, after which
            # the Supervisor kills the container whatever it is doing.
            local deadline=$((SECONDS + 100))
            export RCON_RETRY_SECONDS=5
            if ! python3 "${SCRIPTS_DIR}/rcon.py" "save-all" >/dev/null 2>&1 \
                    || ! python3 "${SCRIPTS_DIR}/rcon.py" "stop" >/dev/null 2>&1; then
                # Still starting, or not answering: a signal makes the server
                # save and stop as well.
                pkill -TERM -P "${pid}" -x java 2>/dev/null || true
            fi
            while kill -0 "${pid}" 2>/dev/null && [ "${SECONDS}" -lt "${deadline}" ]; do
                sleep 1
            done
            kill -0 "${pid}" 2>/dev/null && kill "${pid}" 2>/dev/null || true
        fi
    fi

    for helper in panel backup stats ha-bridge ghost-watcher restart-scheduler; do
        [ -f "${MC_PANEL_STATE}/${helper}.pid" ] \
            && kill "$(cat "${MC_PANEL_STATE}/${helper}.pid")" 2>/dev/null || true
    done

    write_state "stopped"
    exit 0
}
trap graceful_shutdown SIGTERM SIGINT SIGHUP

# ----------------------------------------------------------------------------
# Run a command, or wait, so that a stop is acted on at once. bash runs a trap
# only when the command in the foreground has ended, and `wait` is the one
# thing a signal interrupts: with the server in the foreground the trap above
# never ran before the server was killed.
# ----------------------------------------------------------------------------
interruptible() {
    "$@" &
    wait "$!"
}

nap() { interruptible sleep "$1"; }

# ----------------------------------------------------------------------------
# Say plainly at start whether world backups can copy the world (#570: an image
# without rsync made every backup hold only config files while reporting done).
# A failed check is loud but does not stop the server.
# ----------------------------------------------------------------------------
check_backup_tools() {
    local out
    if out=$(BACKUP_USE_GIT="${BACKUP_USE_GIT}" "${SCRIPTS_DIR}/backup.sh" --check 2>&1); then
        bashio::log.info "${out}"
    else
        bashio::log.error "${out}"
        bashio::log.error "World backups will fail until this is fixed"
    fi
}

# ----------------------------------------------------------------------------
# Warn (log + panel status) when memory_mb leaves the rest of the host too
# little. Never changes the option. stats-collector.py looks again while the
# server runs.
# ----------------------------------------------------------------------------
check_memory_headroom() {
    local msg
    msg=$(python3 "${SCRIPTS_DIR}/memory_check.py" 2>/dev/null) || true
    if [ -n "${msg}" ]; then
        bashio::log.warning "${msg}"
    fi
}

# ----------------------------------------------------------------------------
# Another process is changing the world's folders under the stopped server (a
# world rename, a restore): do not start it before that is done.
# ----------------------------------------------------------------------------
wait_for_hold() {
    local held=0
    while [ -f "${MC_PANEL_STATE}/hold_restart" ] && [ "${held}" -lt 600 ]; do
        nap 1
        held=$((held + 1))
    done
    rm -f "${MC_PANEL_STATE}/hold_restart"
}

# ----------------------------------------------------------------------------
# Run the Minecraft server with auto-restart on crash
# ----------------------------------------------------------------------------
run_server_loop() {
    # Restarts after a crash back off (10 s, 30 s, 1 min, 2 min, then 5 min) and
    # are capped per hour, so a server that dies on every start does not spin
    # forever, and one that was killed once comes straight back.
    local max_crash_restarts=10      # per crash window
    local crash_window_seconds=3600  # one hour
    local backoff_seconds=(10 30 60 120 300)
    local crash_times=()
    local first_iteration=1

    while true; do
        # Re-load config from /data/options.json and re-render server.properties
        # on every JVM start AFTER the first. Without this, the panel's Restart
        # button (which RCON-stops the JVM and lets this loop relaunch it)
        # would keep the previous env vars and the previous server.properties —
        # so changes made in the HA Configuration tab would only take effect on
        # a full Supervisor-level container restart. The first iteration skips
        # this work because main() already ran load_config + render_server_properties
        # right before entering the loop.
        if [ "${first_iteration}" -eq 0 ]; then
            bashio::log.info "Reloading add-on configuration for restart"
            # bashio keeps the options it read first, so they are read again
            # only when they are dropped here, and only while the Supervisor
            # answers: without its answer load_config would end this script.
            if bashio::api.supervisor GET "/addons/self/options/config" false >/dev/null; then
                bashio::cache.flush_all
            else
                bashio::log.warning "Could not read the add-on options again; using the ones from before"
            fi
            # Which world runs and on what server is set up in main(), so a
            # change to these three waits for a restart of the add-on.
            local world_now="${ACTIVE_WORLD}" type_now="${SERVER_TYPE}" version_now="${MINECRAFT_VERSION}"
            load_config
            ACTIVE_WORLD="${world_now}" SERVER_TYPE="${type_now}" MINECRAFT_VERSION="${version_now}"
            ensure_rcon_password
            render_server_properties
            # Only this step hands these to Geyser and takes Floodgate in or out.
            if [ "$(bedrock_settings)" != "${BEDROCK_APPLIED:-}" ] || bedrock_missing; then
                interruptible install_bedrock_support
                BEDROCK_APPLIED="$(bedrock_settings)"
            fi
        fi
        first_iteration=0
        wait_for_hold

        # A restart request is only ever written while the server runs.
        rm -f "${MC_PANEL_STATE}/restart_requested"
        write_state "starting"
        bashio::log.info "Launching Minecraft server"

        # Launch server; script exits with the JVM's exit code. The `|| rc=$?`
        # matters: bashio runs with errexit, and a bare non-zero exit here
        # (a killed JVM is 137) ended run.sh itself, so the loop below never
        # ran and the add-on stayed down (#585).
        local rc=0
        interruptible su-exec minecraft "${SCRIPTS_DIR}/server-launcher.sh" || rc=$?

        write_state "stopped"
        bashio::log.warning "Minecraft server exited with code ${rc}"

        # A world rename holds the relaunch while it moves folders under the
        # stopped server; the panel then restarts the whole add-on.
        wait_for_hold

        # Honour an explicit "no_restart" request from the panel / HA bridge.
        # The flag is cleared after we act on it so future lifecycle events work.
        if [ -f "${MC_PANEL_STATE}/no_restart" ]; then
            rm -f "${MC_PANEL_STATE}/no_restart"
            bashio::log.info "Stop requested; not restarting"
            return 0
        fi

        # A restart someone asked for (the panel's Restart, the
        # bruh_minecraft.restart_server service, auto_restart_schedule) writes
        # restart_requested before it stops the server, so it relaunches even
        # with auto_restart_on_crash off, which only governs crashes.
        if [ -f "${MC_PANEL_STATE}/restart_requested" ]; then
            rm -f "${MC_PANEL_STATE}/restart_requested"
            bashio::log.info "Restart requested — restarting in 3s"
            nap 3
            continue
        fi

        if [ "${AUTO_RESTART_ON_CRASH}" != "true" ]; then
            bashio::log.info "auto_restart_on_crash disabled; exiting"
            return "${rc}"
        fi

        # Clean exits (0) restart automatically — this is the code path the
        # "Restart" button uses (RCON stop = rc 0). Any non-zero exit is a
        # crash: it restarts too, with a backoff and the hourly cap.
        if [ "${rc}" -eq 0 ]; then
            bashio::log.info "Clean exit — restarting in 3s"
            nap 3
            continue
        fi

        case "${rc}" in
            137) bashio::log.warning "The Java process was killed from outside (exit 137, SIGKILL) with no crash report. This is most likely Linux ending it because the host ran out of memory - lower 'memory_mb' if this repeats." ;;
            143) bashio::log.warning "The Java process was stopped by a signal (exit 143, SIGTERM) that did not come from this add-on." ;;
            *)   bashio::log.warning "The Java process crashed (exit ${rc})." ;;
        esac

        local now kept=() t
        now=$(date +%s)
        for t in "${crash_times[@]}"; do
            [ $((now - t)) -lt "${crash_window_seconds}" ] && kept+=("${t}")
        done
        kept+=("${now}")
        crash_times=("${kept[@]}")
        local crash_count=${#crash_times[@]}

        if [ "${crash_count}" -gt "${max_crash_restarts}" ]; then
            bashio::log.fatal "Server stopped ${crash_count} times within an hour (more than ${max_crash_restarts} restarts per hour); giving up. Fix the cause, then start the add-on again."
            return "${rc}"
        fi

        local idx=$((crash_count - 1))
        [ "${idx}" -ge "${#backoff_seconds[@]}" ] && idx=$((${#backoff_seconds[@]} - 1))
        local delay=${backoff_seconds[${idx}]}
        bashio::log.warning "Restarting in ${delay}s (restart ${crash_count} of ${max_crash_restarts} allowed per hour)"
        nap "${delay}"
    done
}

# ----------------------------------------------------------------------------
# Resolve the add-on version for the startup banner.
#
# build.yaml passes `ADDON_VERSION: "{{ version }}"` as a Docker ARG, which
# the HA Supervisor is supposed to render to the real version from
# config.yaml. Some Supervisor build paths (and most local-build flows) skip
# that Jinja rendering, leaving the literal string `{{ version }}` — which
# then shows up in the banner as "BRUH Minecraft v{{ version }}".
#
# The Dockerfile bakes config.yaml into /opt/bruh-mc/config.yaml, so we can
# read the authoritative version with a lightweight YAML parse. Fallback
# chain: env ARG -> config.yaml -> "unknown".
# ----------------------------------------------------------------------------
resolve_addon_version() {
    local candidate="${ADDON_VERSION:-}"
    if [ -z "${candidate}" ] \
       || [ "${candidate}" = "{{ version }}" ] \
       || [ "${candidate}" = "dev" ]; then
        if [ -r /opt/bruh-mc/config.yaml ]; then
            candidate=$(python3 -c '
import sys, yaml
try:
    with open("/opt/bruh-mc/config.yaml") as f:
        print(yaml.safe_load(f).get("version", ""))
except Exception:
    pass
' 2>/dev/null)
        fi
    fi
    ADDON_VERSION="${candidate:-unknown}"
    export ADDON_VERSION
}

# ============================================================================
# Main
# ============================================================================
main() {
    resolve_addon_version
    bashio::log.info "================================================================"
    bashio::log.info " BRUH Minecraft v${ADDON_VERSION:-unknown} starting"
    bashio::log.info "================================================================"

    load_config
    ensure_worlds_layout
    finish_cut_off_restore
    prepare_filesystem
    ensure_rcon_password

    # Start the panel FIRST — before the EULA gate — so a brand-new install
    # can use the first-run wizard to accept the EULA from the UI instead of
    # editing the Configuration tab by hand. If EULA is unset we idle here
    # forever; the wizard writes EULA=true via the Supervisor and the
    # Supervisor restart relaunches us through the normal path.
    prepare_world_pictures
    start_ingress_panel
    deploy_custom_integration
    install_world_card

    if [ "${EULA}" != "true" ]; then
        write_state "waiting_for_setup"
        bashio::log.warning "================================================================"
        bashio::log.warning " EULA not accepted yet — open the add-on's web UI and use the"
        bashio::log.warning " 'Welcome' wizard to accept the Minecraft EULA. The server will"
        bashio::log.warning " start automatically after that. (https://www.minecraft.net/eula)"
        bashio::log.warning "================================================================"
        # Idle. The Supervisor will SIGTERM us on restart once EULA is set;
        # graceful_shutdown picks that up.
        while true; do nap 3600; done
    fi
    bashio::log.info "Minecraft EULA accepted"

    # .upgrade-to is the panel's "Upgrade this world" press: honoured even
    # with auto_update_server off, because somebody just asked for it.
    if [ "${AUTO_UPDATE_SERVER}" = "true" ] || [ ! -s "${MC_SERVER_DIR}/server.jar" ] \
            || [ -s "${MC_SERVER_DIR}/.upgrade-to" ]; then
        interruptible download_server_jar
    else
        bashio::log.info "Auto-update disabled; reusing existing server.jar"
    fi

    render_server_properties
    interruptible install_plugins
    interruptible install_popular_plugins
    interruptible install_bedrock_support
    BEDROCK_APPLIED="$(bedrock_settings)"
    install_sight
    cleanup_duplicate_plugins

    check_backup_tools
    check_memory_headroom
    start_backup_watcher
    start_stats_collector
    start_ha_bridge
    start_ghost_watcher
    start_restart_scheduler
    announce_when_findable announce_ha_discovery

    run_server_loop
}

main "$@"
