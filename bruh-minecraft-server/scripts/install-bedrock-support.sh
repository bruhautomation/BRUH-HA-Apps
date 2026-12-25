#!/bin/bash
# ============================================================================
# install-bedrock-support.sh
# ----------------------------------------------------------------------------
# Install Geyser + Floodgate so Minecraft Bedrock Edition clients (iOS, Android,
# Windows 10/11, Xbox, Switch, PS) can connect to our Java Edition server.
#
# * Geyser     — protocol bridge: Bedrock UDP:19132 <-> Java TCP:25565
# * Floodgate  — lets Bedrock players join without a Java (Mojang/MSFT) account
#
# For the Bukkit family it downloads the latest build straight from GeyserMC's
# v2 API. The API always redirects to the newest stable jar for the requested
# loader + project, so existing installs stay current automatically on every
# add-on restart. For Fabric it takes the build for this Minecraft version
# from Modrinth, with the Fabric API Geyser needs.
#
# Behaviour matrix:
#   server_type=paper|purpur|folia  -> downloads the "spigot" variant
#   server_type=fabric              -> downloads Geyser, Floodgate and Fabric API
#   server_type=vanilla|forge       -> not supported; logs a warning and exits 0
#   --remove (the option is off)    -> removes what an earlier run installed
# ============================================================================

set -o pipefail

MC_SERVER_DIR="${MC_SERVER_DIR:-/config/minecraft}"
SERVER_TYPE="${SERVER_TYPE:-paper}"
PLUGINS_DIR="${MC_SERVER_DIR}/plugins"
MODS_DIR="${MC_SERVER_DIR}/mods"
# Resolve our own directory so we can invoke sibling helpers (patch-geyser-config.py).
# BRUH_MC_SCRIPTS_DIR is an escape hatch used by the test harness when the
# script is run via `bash -c "<source>"` (in which case $0 = "bash" and the
# cd-dirname trick resolves to the CWD instead of the real scripts dir).
SCRIPT_DIR="${BRUH_MC_SCRIPTS_DIR:-$(cd "$(dirname "${0}")" 2>/dev/null && pwd)}"
SCRIPT_DIR="${SCRIPT_DIR:-/opt/bruh-mc/scripts}"

# shellcheck source=fetch.sh
. "${SCRIPT_DIR}/fetch.sh"

log()  { printf '[bedrock-support] %s\n' "$*" >&2; }
warn() { printf '[bedrock-support] WARN: %s\n' "$*" >&2; }

# What looking for a newer build of the jar $1 came to, for the panel.
note_check() {
    MC_SERVER_DIR="${MC_SERVER_DIR}" python3 "${SCRIPT_DIR}/note-check.py" "$@" || true
}

# Only this script notes a jar as missing, so what an earlier run could not
# fetch is dropped here, whatever this one is for: another kind of server,
# another way to sign in, or none of it any more.
note_check --forget-missing

# What this script put into the world: the Minecraft version it was for, then
# one file per line, from the server folder. `--remove` takes away exactly
# that; a Geyser somebody put there themselves is not in it.
RECORD="${MC_SERVER_DIR}/.bedrock-support"

remove_installed() {
    local f
    if [ -f "${RECORD}" ]; then
        tail -n +2 "${RECORD}" | while IFS= read -r f; do
            case "${f}" in plugins/*.jar|mods/*.jar) ;; *) continue ;; esac
            [ -f "${MC_SERVER_DIR}/${f}" ] || continue
            # The owner's `plugins:` list put its own copy in that place.
            case "${PLUGIN_LIST:-}" in *"${f##*/}"*) continue ;; esac
            rm -f "${MC_SERVER_DIR:?}/${f}" && log "Removed ${f}: Bedrock support is off"
        done
        rm -f "${RECORD}"
    fi
    for f in "${PLUGINS_DIR}"/[Gg]eyser*.jar "${MODS_DIR}"/[Gg]eyser*.jar; do
        [ -f "${f}" ] || continue
        warn "Bedrock support is off, but ${f#"${MC_SERVER_DIR}/"} is still there, so Bedrock players can join."
        warn "If you did not put it there: switch enable_bedrock_support on and restart the add-on, then off and restart again, or delete the file."
        note_check "${f##*/}" kept "Bedrock support is off in Configuration"
    done
}

if [ "${1:-}" = "--remove" ]; then
    remove_installed
    exit 0
fi

# Read a key from the ACTIVE world's server.properties and undo Java's
# Properties.store() escaping (Minecraft re-saves the file on shutdown using
# that format, which writes `:` as `\:`, `§a` for color codes, etc.).
# Without the unescape, Geyser's MOTD would show a literal `§a` to
# Bedrock players instead of the color code, and any motd with a `:` would
# include a stray backslash.
read_prop() {
    local key="$1" default="${2:-}" line raw
    line=$(grep -E "^${key}=" "${MC_SERVER_DIR}/server.properties" 2>/dev/null | head -n 1 || true)
    if [ -z "${line}" ]; then
        printf '%s' "${default}"
        return
    fi
    raw="${line#*=}"
    # Fast path: no escapes, return as-is.
    case "${raw}" in
        *\\*) ;;
        *) printf '%s' "${raw}"; return ;;
    esac
    # Delegate to Python for proper Java-properties unescape (handles \:,
    # \=, \#, \!, \\, \n, \t, \r, and \uXXXX). Bash's parameter expansion
    # can't do the unicode case cleanly.
    python3 -c '
import sys
def unesc(v):
    out = []; i = 0
    while i < len(v):
        c = v[i]
        if c != "\\" or i + 1 >= len(v):
            out.append(c); i += 1; continue
        n = v[i + 1]
        if n in ":=# !\\": out.append(n); i += 2
        elif n == "n": out.append("\n"); i += 2
        elif n == "t": out.append("\t"); i += 2
        elif n == "r": out.append("\r"); i += 2
        elif n == "u" and i + 5 < len(v):
            try: out.append(chr(int(v[i+2:i+6], 16))); i += 6
            except ValueError: out.append(c); i += 1
        else: out.append(c); i += 1
    return "".join(out)
sys.stdout.write(unesc(sys.argv[1]))
' "${raw}"
}

# Map our server_type to Geyser's platform slug. Also pick the right
# destination dir (plugins/ for Bukkit-API servers, mods/ for Fabric).
#
# NOTES on GeyserMC's v2 API slugs (ground truth: the `downloads` keys in
# https://download.geysermc.org/v2/projects/{geyser,floodgate}/versions/latest/builds/latest):
# * Geyser:    spigot | fabric | bungeecord | velocity | neoforge | standalone | viaproxy
# * Floodgate: spigot | bungee  | velocity  | neoforge
#   -> There is NO `floodgate/fabric`; it is on Modrinth, where all of the
#      Fabric mods are taken from (install_fabric_mods).
# Using "paper" was the 1.0.3 bug — it returns HTTP 404.
INSTALL_FLOODGATE=1
case "${SERVER_TYPE}" in
    paper|purpur|folia)
        GEYSER_VARIANT="spigot"
        FLOODGATE_VARIANT="spigot"
        DEST_DIR="${PLUGINS_DIR}"
        ;;
    fabric)
        GEYSER_VARIANT="fabric"
        FLOODGATE_VARIANT="fabric"
        DEST_DIR="${MODS_DIR}"
        ;;
    *)
        warn "server_type=${SERVER_TYPE} doesn't support Geyser auto-install."
        warn "For vanilla/forge, run Geyser-Standalone as a separate proxy and"
        warn "disable 'enable_bedrock_support' to stop seeing this message."
        exit 0
        ;;
esac

# Resolve the requested auth-type up-front so we know whether to include
# Floodgate. **When auth-type=offline we MUST NOT install Floodgate** —
# Geyser delegates auth to Floodgate whenever it's loaded, and Floodgate
# requires every Bedrock client to have an Xbox XUID. That's the exact
# "Please log into Xbox to join this server." kick users hit even after
# patching the Geyser config to auth-type: offline. See DOCS #troubleshooting.
resolve_auth_type() {
    local requested="${BRUH_GEYSER_AUTH_TYPE:-auto}"
    case "${requested}" in
        floodgate|online|offline)
            printf '%s' "${requested}"
            ;;
        *)
            # "auto" and any bogus value fall through to the inference path,
            # keyed off the active world's online-mode (per-world setting).
            if [ "$(read_prop online-mode true)" = "true" ]; then
                printf 'floodgate'
            else
                printf 'offline'
            fi
            ;;
    esac
}

AUTH_TYPE=$(resolve_auth_type)
if [ "${AUTH_TYPE}" = "offline" ]; then
    INSTALL_FLOODGATE=0
fi

mkdir -p "${DEST_DIR}"

# Remove any previously-installed Floodgate jar when we're in offline mode.
# Leaving it in place would re-trigger the Xbox-login kick on the next boot
# because Geyser still routes auth through Floodgate whenever the jar is
# present, irrespective of auth-type. Match both Spigot + Fabric naming.
remove_floodgate_jar_if_present() {
    local removed=0
    shopt -s nullglob
    for f in "${PLUGINS_DIR}"/floodgate-*.jar "${MODS_DIR}"/floodgate-*.jar; do
        [ -f "${f}" ] || continue
        log "Removing stale Floodgate jar for offline auth: ${f}"
        rm -f "${f}" && removed=1
    done
    shopt -u nullglob
    return ${removed}
}
if [ "${INSTALL_FLOODGATE}" = "0" ] && [ "${AUTH_TYPE}" = "offline" ]; then
    remove_floodgate_jar_if_present || true
fi

is_jar() { [ "$(head -c 2 "$1" 2>/dev/null | tr -d '\0')" = "PK" ]; }

# The file of $1 (geyser, floodgate, fabric-api) the server loads: ours, or one
# the owner put there.
have() {
    local f
    for f in "${DEST_DIR}"/*.jar; do
        case "$(basename "${f,,}")" in "$1"*) ;; *) continue ;; esac
        is_jar "${f}" && printf '%s' "${f##*/}" && return 0
    done
    return 1
}

# Geyser stops itself when Floodgate is to sign the players in and is not there.
can_join() {
    have geyser >/dev/null && { [ "${AUTH_TYPE}" != "floodgate" ] || have floodgate >/dev/null; }
}

# The newest $1 did not come, or not whole: what that means for who can join, in
# the log and for the panel. $2 = our file for it, $3 = why, $4 = why in the
# panel's words. An address of ours that is refused has moved, and asking again
# will not help: that is an error. A site that is down for a while is not.
could_not_fetch() {
    local name="${1^}" there="$2" level=WARN then="tablets, phones and consoles cannot join yet"
    [ "$1" != "fabric-api" ] || name="Fabric API"
    ! fetch_gone || level=ERROR
    if is_jar "${DEST_DIR}/$2" || there=$(have "$1"); then
        then="."
        ! can_join || then=", so tablets, phones and consoles can still join."
        log "${level}: Could not look for a newer ${name} ($3). The installed one stays${then}"
        note_check "${there}" failed "$4"
    else
        [ "$1" != "floodgate" ] || [ "${AUTH_TYPE}" = "floodgate" ] \
            || then="tablets, phones and consoles need a Java account to join"
        log "${level}: ${name} could not be downloaded ($3), so ${then}. It is tried again when the server or the add-on restarts."
        note_check "$2" missing "$4"
    fi
}

install_jar() {
    local project="$1" variant="$2" filename="$3"
    local dest="${DEST_DIR}/${filename}"
    local url="https://download.geysermc.org/v2/projects/${project}/versions/latest/builds/latest/downloads/${variant}"
    local tmp="${dest}.tmp" since=() result=updated

    log "Fetching ${project} (${variant}) -> ${filename}"
    # --remote-time + -z lets the server skip the body if we already have
    # the newest build, so restarts don't redownload unchanged plugins. A file
    # that is no jar is a page an earlier version saved under this name.
    if is_jar "${dest}"; then since=(-z "${dest}"); else rm -f "${dest}"; fi
    rm -f "${tmp}"
    if ! fetch --max-time 300 --remote-time "${since[@]}" -o "${tmp}" "${url}"; then
        could_not_fetch "${project}" "${filename}" "$(fetch_why)" "the download did not finish"
    elif [ ! -s "${tmp}" ] && [ -s "${dest}" ]; then
        log "${filename} already up-to-date"
        note_check "${filename}" current
    elif ! is_jar "${tmp}"; then
        could_not_fetch "${project}" "${filename}" "what download.geysermc.org sent is not a plugin" \
            "the download was not a plugin"
    else
        cmp -s "${tmp}" "${dest}" && result=current
        mv -f "${tmp}" "${dest}"
        chown minecraft:minecraft "${dest}" 2>/dev/null || true
        log "installed ${filename} ($(du -h "${dest}" | cut -f1))"
        note_check "${filename}" "${result}"
    fi
    rm -f "${tmp}"
}

# ----------------------------------------------------------------------------
# Geyser's default auth-type is "online", which prompts every Bedrock client
# with "Please log into Xbox to join this server." We write the value from
# $BRUH_GEYSER_AUTH_TYPE (already resolved to $AUTH_TYPE at the top of the
# script), the MTU from $BRUH_GEYSER_MTU, validate-bedrock-login and the
# MOTD into Geyser's config.yml, in whichever layout it is (Geyser 2.9 moved
# `remote.auth-type` to `java.auth-type` and `mtu` under `advanced.bedrock`;
# patch-geyser-config.py --managed knows both). The file is the ONLY place
# they are set: Geyser reads every `GEYSER_*` environment variable as an
# override and warns "does not match any config option" about each one
# that is not, which is what GEYSER_AUTH_TYPE and GEYSER_MTU did up to
# 1.17.7 — hence the BRUH_ prefix, which Geyser ignores. Safe to re-run:
# idempotent and preserves the rest of the user's config.
# ----------------------------------------------------------------------------
configure_geyser() {
    local plugin_dir="${PLUGINS_DIR}/Geyser-Spigot"
    [ "${SERVER_TYPE}" != "fabric" ] || plugin_dir="${MC_SERVER_DIR}/config/Geyser-Fabric"
    local cfg="${plugin_dir}/config.yml"
    local auth_type="${AUTH_TYPE:-$(resolve_auth_type)}"
    local mtu="${BRUH_GEYSER_MTU:-1400}"

    mkdir -p "${plugin_dir}"

    local motd
    motd="$(read_prop motd 'A BRUH Minecraft')"
    local motd_sub="Powered by BRUH HA Apps"

    log "Resolved Geyser auth-type: ${auth_type} (requested='${BRUH_GEYSER_AUTH_TYPE:-auto}', online-mode='$(read_prop online-mode true)')"

    # The REAL fix for "Please log into Xbox to join this server.":
    # Geyser validates the Bedrock client's signed Xbox Live JWT chain
    # in LoginEncryptionUtils.encryptConnectionWithCert() *before* any
    # auth-type / Floodgate logic runs. The gate is
    # `advanced.bedrock.validate-bedrock-login` (default true). When
    # it's true and the client's chain is unsigned (LAN devices,
    # cracked clients, family Bedrock with no Xbox session), Geyser
    # kicks with the exact message we've been chasing — regardless of
    # auth-type. It is false in offline mode and the secure default
    # (true) in online / floodgate modes.
    local validate="true"
    if [ "${auth_type}" = "offline" ]; then
        validate="false"
    fi

    # MTU tuning: lowering from 1400 -> 1200 is the #1 fix for the iOS
    # "Connecting multiplayer server..." hang. Wi-Fi routers + cellular
    # hot-spots commonly fragment UDP at ~1400 and RakNet's login
    # handshake silently stalls.
    if [ ! -f "${cfg}" ]; then
        # Fresh install: stage a minimal file in Geyser's current layout
        # (2.9+). Geyser fills in defaults for every key we don't specify on
        # first boot, and migrates the file's layout itself if it is older.
        local motd_q sub_q
        motd_q=$(printf '%s' "${motd}" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g')
        sub_q=$(printf '%s' "${motd_sub}" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g')
        log "Staging fresh Geyser config at ${cfg} (auth-type: ${auth_type}, validate-bedrock-login: ${validate}, mtu: ${mtu})"
        cat > "${cfg}" <<YAML
# Managed by BRUH Minecraft add-on.
# java.auth-type, advanced.bedrock.mtu, advanced.bedrock.validate-bedrock-login
# and the MOTD are re-asserted on every add-on boot from the add-on options.
# See the README / DOCS for the tradeoffs between floodgate / offline /
# online. Every other key here is free for you to edit — Geyser fills in
# defaults for anything we haven't set.
java:
  auth-type: ${auth_type}
motd:
  primary-motd: "${motd_q}"
  secondary-motd: "${sub_q}"
advanced:
  bedrock:
    # Lower from 1400 to 1200 if iOS clients hang on "Connecting
    # multiplayer server…" — Wi-Fi routers often fragment UDP at 1400.
    mtu: ${mtu}
    # When false, Geyser skips validating the Bedrock client's signed
    # Xbox Live JWT chain — required so family LAN / cracked clients
    # can join a server with auth-type: offline.
    validate-bedrock-login: ${validate}
YAML
    else
        log "Geyser config exists at ${cfg} ($(stat -c '%s bytes, %y' "${cfg}" 2>/dev/null || echo '?'))"
        local layout
        if layout=$(python3 "${SCRIPT_DIR}/patch-geyser-config.py" --managed \
                "${cfg}" "${auth_type}" "${mtu}" "${validate}" "${motd}" "${motd_sub}"); then
            log "  - ${layout} layout: auth-type ${auth_type}, mtu ${mtu}, validate-bedrock-login ${validate}, motd \"${motd}\""
        else
            warn "  ! could not write the Geyser options into ${cfg}"
            warn "  ! Bedrock clients may still see 'Please log into Xbox'"
        fi
    fi

    chown -R minecraft:minecraft "${plugin_dir}" 2>/dev/null || true
}

# ----------------------------------------------------------------------------
# Fabric. A Fabric mod is built for one Minecraft version, and a server with a
# mod for another one, or without the Fabric API a mod needs, does not start at
# all. GeyserMC's download is only ever the newest build, so these come from
# Modrinth, which lists them by version. When there is no Geyser for this
# version the mods go, and the server starts without Bedrock players.
# ----------------------------------------------------------------------------
FABRIC_MODS="Geyser-Fabric.jar floodgate-fabric.jar fabric-api-for-geyser.jar"

remove_fabric_mods() {
    local f
    for f in ${FABRIC_MODS}; do rm -f "${MODS_DIR:?}/${f}"; done
}

# A jar in mods/ that starts with $1 and is not one of ours: the owner's own,
# and two of one mod do not load.
own_fabric_mod() {
    local f
    for f in "${MODS_DIR}"/*.jar; do
        f=$(basename "${f}")
        case " ${FABRIC_MODS} " in *" ${f} "*) continue ;; esac
        case "${f,,}" in "$1"*) printf '%s' "${f}"; return 0 ;; esac
    done
    return 1
}

# $1 = Modrinth project, $2 = file name in mods/. 0: there, newest build.
# Else WHY and NOTE say why not, for could_not_fetch. 1: no build for this
# Minecraft version. 2: no answer or a bad download.
install_fabric_mod() {
    local dest="${MODS_DIR}/$2" listing row url sha512
    log "Asking Modrinth for $1 for Minecraft ${MC_VERSION}"
    listing=$(fetch --max-time 30 -G \
        --data-urlencode 'loaders=["fabric"]' \
        --data-urlencode "game_versions=[\"${MC_VERSION}\"]" \
        "https://api.modrinth.com/v2/project/$1/version") \
        || { WHY="$(fetch_why)" NOTE="Modrinth did not answer"; return 2; }
    row=$(printf '%s' "${listing}" | jq -r '
        (map(select(.version_type == "release"))) as $releases
        | (if ($releases | length) > 0 then $releases else . end)
        | .[0] // empty
        | (first(.files[] | select(.primary)) // .files[0])
        | "\(.url)\t\(.hashes.sha512)"') \
        || { NOTE="Modrinth's answer could not be read" WHY="${NOTE}"; return 2; }
    if [ -z "${row}" ]; then
        NOTE="there is no Fabric build of it for Minecraft ${MC_VERSION} yet" WHY="${NOTE}"
        return 1
    fi
    url="${row%%$'\t'*}"
    sha512="${row##*$'\t'}"
    if [ -s "${dest}" ] && [ "$(sha512sum "${dest}" | cut -d' ' -f1)" = "${sha512}" ]; then
        log "$2 already up-to-date"
        note_check "$2" current
        return 0
    fi
    if ! fetch --max-time 300 -o "${dest}.tmp" "${url}" \
            || [ "$(sha512sum "${dest}.tmp" | cut -d' ' -f1)" != "${sha512}" ]; then
        WHY="$(fetch_why)" NOTE="the download did not finish"
        WHY="${WHY:-what came is not the file Modrinth published}"
        rm -f "${dest}.tmp"
        return 2
    fi
    mv -f "${dest}.tmp" "${dest}"
    chown minecraft:minecraft "${dest}" 2>/dev/null || true
    log "installed $2 ($(du -h "${dest}" | cut -f1))"
    note_check "$2" updated
}

# Whether what an earlier start left in mods/ is for this Minecraft version.
same_version() { [ "$(head -n 1 "${RECORD}" 2>/dev/null)" = "${MC_VERSION}" ]; }

install_fabric_mods() {
    local own rc=0 what=geyser file=Geyser-Fabric.jar
    if own=$(own_fabric_mod geyser); then
        log "Using the Geyser that is in mods/ already (${own})"
        remove_fabric_mods
        return 0
    fi
    install_fabric_mod geyser Geyser-Fabric.jar || rc=$?
    if [ "${rc}" -eq 0 ]; then
        if own=$(own_fabric_mod fabric-api); then
            log "Using the Fabric API that is in mods/ already (${own})"
            rm -f "${MODS_DIR}/fabric-api-for-geyser.jar"
        else
            install_fabric_mod fabric-api fabric-api-for-geyser.jar || rc=$?
            [ "${rc}" -eq 0 ] || what=fabric-api file=fabric-api-for-geyser.jar
        fi
    fi
    if [ "${rc}" -ne 0 ]; then
        if [ "${rc}" -eq 1 ] || ! same_version || ! have geyser >/dev/null || ! have fabric-api >/dev/null; then
            remove_fabric_mods
            could_not_fetch geyser Geyser-Fabric.jar "${WHY}" "${NOTE}"
            return 1
        fi
        could_not_fetch "${what}" "${file}" "${WHY}" "${NOTE}"
    fi
    if [ "${INSTALL_FLOODGATE}" = "1" ]; then
        if own=$(own_fabric_mod floodgate); then
            log "Using the Floodgate that is in mods/ already (${own})"
            rm -f "${MODS_DIR}/floodgate-fabric.jar"
        else
            install_fabric_mod floodgate floodgate-fabric.jar || {
                same_version || rm -f "${MODS_DIR}/floodgate-fabric.jar"
                could_not_fetch floodgate floodgate-fabric.jar "${WHY}" "${NOTE}"
            }
        fi
    fi
}

write_record() {
    local f
    {
        printf '%s\n' "${MC_VERSION}"
        for f in "$@"; do
            [ ! -f "${DEST_DIR}/${f}" ] || printf '%s/%s\n' "$(basename "${DEST_DIR}")" "${f}"
        done
    } > "${RECORD}"
}

MC_VERSION=$(jq -r '.version // empty' "${MC_SERVER_DIR}/.server-meta.json" 2>/dev/null || true)

if [ "${SERVER_TYPE}" = "fabric" ]; then
    if ! install_fabric_mods; then
        write_record
        exit 0
    fi
    # shellcheck disable=SC2086
    write_record ${FABRIC_MODS}
else
    # The jars are named by convention so the server picks them up automatically.
    install_jar geyser "${GEYSER_VARIANT}" "Geyser-${GEYSER_VARIANT^}.jar"

    if [ "${INSTALL_FLOODGATE}" = "1" ]; then
        install_jar floodgate "${FLOODGATE_VARIANT}" "floodgate-${FLOODGATE_VARIANT}.jar"
    fi
    write_record "Geyser-${GEYSER_VARIANT^}.jar" "floodgate-${FLOODGATE_VARIANT}.jar"
fi
if [ "${AUTH_TYPE}" = "offline" ]; then
    log "Floodgate NOT installed (auth-type=offline) — Bedrock clients join without any Xbox sign-in"
fi

# Configure Geyser config on every boot regardless of Floodgate presence —
# that's where auth-type lives, and it needs to match what the user asked
# for even when we didn't touch the Floodgate jar.
configure_geyser

if can_join; then
    log "Bedrock support ready. Bedrock clients connect to this host on UDP:19132"
fi
