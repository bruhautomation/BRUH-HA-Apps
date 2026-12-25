#!/bin/bash
# ============================================================================
# download-server.sh
# ----------------------------------------------------------------------------
# Resolve the requested SERVER_TYPE + MINECRAFT_VERSION to a concrete jar URL,
# download it (with caching + checksum) and install it at server.jar.
#
# Supported server types:
#   paper   - PaperMC  (https://api.papermc.io/v2/projects/paper)
#   purpur  - PurpurMC (https://api.purpurmc.org/v2/purpur)
#   folia   - PaperMC  (https://api.papermc.io/v2/projects/folia)
#   vanilla - Mojang   (piston-meta version manifest)
#   fabric  - Fabric installer (https://meta.fabricmc.net)
#   forge   - Forge installer (https://files.minecraftforge.net)
# ============================================================================

set -euo pipefail

SERVER_TYPE="${SERVER_TYPE:-paper}"
VERSION_REQ="${MINECRAFT_VERSION:-LATEST}"
MC_SERVER_DIR="${MC_SERVER_DIR:-/config/minecraft}"
SERVER_CACHE="${SERVER_CACHE:-/data/server-cache}"
MC_PANEL_STATE="${MC_PANEL_STATE:-/data/panel}"

JAR_PATH="${MC_SERVER_DIR}/server.jar"
META_PATH="${MC_SERVER_DIR}/.server-meta.json"

log() { printf '[download-server] %s\n' "$*" >&2; }

# shellcheck source=fetch.sh
. "$(dirname "${BASH_SOURCE[0]}")/fetch.sh"

# An address that is only asked because another one failed: the first failure is
# the one worth telling, so this one leaves fetch_why and fetch_gone as they are.
fetch_fallback() (
    FETCH_ANSWER="$(mktemp)"
    trap 'rm -f "${FETCH_ANSWER}"' EXIT
    fetch "$@"
)

# Read the version + build of the jar that's currently installed (if any),
# so we can emit a clear "X -> Y" line when auto-update bumps the server.
read_installed_version() {
    [ -f "${META_PATH}" ] || { printf 'none'; return; }
    local v b
    v=$(jq -r '.version // empty' < "${META_PATH}" 2>/dev/null)
    b=$(jq -r '.build   // empty' < "${META_PATH}" 2>/dev/null)
    if [ -n "${v}" ] && [ -n "${b}" ] && [ "${b}" != "null" ]; then
        printf '%s build %s' "${v}" "${b}"
    elif [ -n "${v}" ]; then
        printf '%s' "${v}"
    else
        printf 'unknown'
    fi
}

# A world is never moved to a new Minecraft version behind its owner's back.
# An upgrade rewrites the world's chunks for the new version and cannot be
# undone, and plugins built for the old one may not load — so under LATEST a
# world that already runs a version keeps it (and keeps getting newer server
# builds of it), and the move happens when somebody asks for it: the panel's
# "Upgrade this world" writes the version to UPGRADE_MARKER after taking a
# backup, and the add-on restart that follows lands here. A new world, with
# nothing installed yet, starts on the newest stable version.
UPGRADE_MARKER="${MC_SERVER_DIR}/.upgrade-to"

# $1 = newest resolved version, $2 = the one it runs when the record cannot be
# trusted for it; prints the one to install.
hold_world_version() {
    local newest="$1" requested current
    requested=$(cat "${UPGRADE_MARKER}" 2>/dev/null | tr -d '[:space:]' || true)
    if [ -n "${requested}" ] \
            && printf '%s' "${requested}" | grep -Eq '^[0-9]+\.[0-9]+(\.[0-9]+)?$'; then
        log "Upgrading this world to Minecraft ${requested}, as asked from the panel"
        printf '%s' "${requested}"
        return 0
    fi
    current="${2:-$(jq -r '.version // empty' "${META_PATH}" 2>/dev/null || true)}"
    if [ -n "${current}" ] && [ -s "${JAR_PATH}" ] && [ "${current}" != "${newest}" ] \
            && printf '%s' "${current}" | grep -Eq '^[0-9]+\.[0-9]+(\.[0-9]+)?$'; then
        log "Keeping this world on Minecraft ${current}; ${newest} is available — upgrade it from the panel's Add-ons tab"
        printf '%s' "${current}"
        return 0
    fi
    printf '%s' "${newest}"
}

write_meta() {
    local version="$1" build="$2" src_url="$3"
    # The upgrade that was asked for has happened.
    rm -f "${UPGRADE_MARKER}" 2>/dev/null || true
    cat > "${META_PATH}" <<JSON
{
  "server_type": "${SERVER_TYPE}",
  "version": "${version}",
  "build": "${build}",
  "source_url": "${src_url}",
  "installed_at": $(date +%s)
}
JSON
}

# ------------------------- version resolvers -------------------------

# PaperMC's v2 API (api.papermc.io/v2) is deprecated in favour of the v3
# "fill" API (fill.papermc.io/v3). v3 enforces a descriptive User-Agent and
# returns full download URLs + sha256 checksums per build. We resolve through
# v3 first and fall back to v2 if anything about the v3 response surprises us,
# so a download never silently fails while v2 is still served.
PAPER_V3="https://fill.papermc.io/v3/projects"
PAPER_V2="https://api.papermc.io/v2/projects"
PAPER_UA="BRUH-Minecraft-Server/${ADDON_VERSION:-dev} (+https://github.com/bruhautomation/BRUH-HA-Apps)"

# Every release-shaped version a paper-like project publishes, newest first,
# one per line, from the v3 or v2 project JSON on stdin. Release-shaped is
# `X.Y` or `X.Y.Z` with nothing after it: Minecraft moved from 1.21.11 to
# year-based numbers (26.1, 26.2 …), and a filter that only accepted `1.x`
# — written when `26.1.2` looked like a stray rebuild marker — kept LATEST
# on 1.21.11 for good, four releases behind, which Paper itself then
# warned about on every boot. Pre-releases (`-rc-3`, `-pre5`) carry a
# suffix and are never release-shaped.
paper_versions_desc() {
    # v3 shape: {"versions":{"1.21":["1.21.4",...]}} (object of arrays).
    # v2 shape: {"versions":["1.21","1.21.1",...]} (flat array).
    jq -r '
        (.versions
            | if type == "object" then [.[][]] else . end)
        | map(select(type == "string" and test("^[0-9]+\\.[0-9]+(\\.[0-9]+)?$")))
        | unique
        | sort_by(split(".") | map(tonumber))
        | reverse
        | .[]
    '
}

# The newest release-shaped version (see above). Exposed as a function so
# tests can feed it captured API JSON.
paper_pick_version() {
    paper_versions_desc | head -n 1
}

# Whether a v3 builds JSON on stdin has at least one STABLE build.
paper_has_stable_v3() {
    jq -e '
        (if type == "object" then (.builds // []) else . end)
        | any(.[]; .channel == "STABLE")
    ' >/dev/null
}

# Given builds JSON on stdin (v3), emit "<build_id>\t<url>\t<sha256>" for the
# newest STABLE build (or newest of any channel when no stable exists, e.g.
# right after a fresh MC release). v3 builds endpoint returns either a bare
# array or {"builds":[...]}; handle both.
paper_pick_build_v3() {
    jq -r '
        (if type == "object" then (.builds // []) else . end)
        | (map(select(.channel == "STABLE"))) as $stable
        | (if ($stable | length) > 0 then $stable else . end)
        | sort_by(.id)
        | last
        | (.downloads["server:default"] // .downloads.application) as $d
        | "\(.id)\t\($d.url)\t\($d.checksums.sha256 // "")"
    '
}

download_paper_v3() {
    local project="$1" version="$2"
    local builds_json line build url sha256
    builds_json=$(fetch -A "${PAPER_UA}" \
        "${PAPER_V3}/${project}/versions/${version}/builds") || return 1
    line=$(printf '%s' "${builds_json}" | paper_pick_build_v3) || return 1
    build=$(printf '%s' "${line}" | cut -f1)
    url=$(printf '%s' "${line}" | cut -f2)
    sha256=$(printf '%s' "${line}" | cut -f3)
    [ -n "${build}" ] && [ "${build}" != "null" ] && [ -n "${url}" ] && [ "${url}" != "null" ] \
        || return 1

    local jar_name="${project}-${version}-${build}.jar"
    local cache="${SERVER_CACHE}/${jar_name}"
    if [ ! -f "${cache}" ]; then
        log "Downloading ${project} ${version} build ${build} (v3)"
        fetch -A "${PAPER_UA}" -o "${cache}.tmp" "${url}" || return 1
        if [ -n "${sha256}" ] && command -v sha256sum >/dev/null 2>&1; then
            if ! echo "${sha256}  ${cache}.tmp" | sha256sum -c - >/dev/null 2>&1; then
                log "Checksum mismatch for ${jar_name}; discarding"
                rm -f "${cache}.tmp"
                return 1
            fi
        fi
        mv "${cache}.tmp" "${cache}"
    else
        log "Using cached ${jar_name}"
    fi
    cp -f "${cache}" "${JAR_PATH}"
    write_meta "${version}" "${build}" "${url}"
}

download_paper_v2() {
    local project="$1" version="$2"
    local build url
    build=$(fetch_fallback "${PAPER_V2}/${project}/versions/${version}" \
            | jq -r '.builds[-1]')
    [ -n "${build}" ] && [ "${build}" != "null" ] \
        || { log "Could not resolve ${project} build for ${version} (v2)"; return 1; }
    local jar_name="${project}-${version}-${build}.jar"
    url="${PAPER_V2}/${project}/versions/${version}/builds/${build}/downloads/${jar_name}"
    local cache="${SERVER_CACHE}/${jar_name}"
    if [ ! -f "${cache}" ]; then
        log "Downloading ${project} ${version} build ${build} (v2 fallback)"
        fetch_fallback -o "${cache}.tmp" "${url}" || return 1
        mv "${cache}.tmp" "${cache}"
    else
        log "Using cached ${jar_name}"
    fi
    cp -f "${cache}" "${JAR_PATH}"
    write_meta "${version}" "${build}" "${url}"
}

download_paper_like() {
    local project="$1"  # paper | folia
    local version proj_json

    if [ "${VERSION_REQ}" = "LATEST" ] || [ "${VERSION_REQ}" = "SNAPSHOT" ]; then
        proj_json=$(fetch -A "${PAPER_UA}" "${PAPER_V3}/${project}")
        version=$(printf '%s' "${proj_json}" | paper_pick_version 2>/dev/null)
        if [ -n "${version}" ] && [ "${VERSION_REQ}" = "LATEST" ]; then
            # LATEST is the newest STABLE release: a brand-new Minecraft
            # version is published with only alpha/beta builds for a while,
            # and those are what SNAPSHOT is for. Walk the newest few
            # versions and take the first that has a stable build.
            local candidate stable=""
            while read -r candidate; do
                [ -n "${candidate}" ] || continue
                if fetch -A "${PAPER_UA}" \
                        "${PAPER_V3}/${project}/versions/${candidate}/builds" \
                        | paper_has_stable_v3; then
                    stable="${candidate}"
                    break
                fi
            done < <(printf '%s' "${proj_json}" | paper_versions_desc 2>/dev/null | head -n 4)
            [ -n "${stable}" ] && version="${stable}"
        fi
        if [ -z "${version}" ]; then
            # v3 unreachable / shape changed — resolve the version off v2.
            version=$(fetch_fallback "${PAPER_V2}/${project}" | paper_pick_version)
        fi
        if [ -n "${version}" ] && [ "${VERSION_REQ}" = "LATEST" ]; then
            version=$(hold_world_version "${version}")
        fi
    else
        version="${VERSION_REQ}"
    fi
    [ -n "${version}" ] || { log "Could not resolve ${project} version"; return 1; }

    if download_paper_v3 "${project}" "${version}"; then
        return 0
    fi
    log "v3 download failed for ${project} ${version}; trying deprecated v2 API"
    download_paper_v2 "${project}" "${version}"
}

download_purpur() {
    local version build url
    # Purpur's `versions` array is not strictly chronological, so pick the
    # highest release-shaped entry by numeric version rather than by
    # position. Release-shaped includes the year-based numbers Minecraft
    # uses from 26.1 on; see paper_versions_desc.
    if [ "${VERSION_REQ}" = "LATEST" ]; then
        version=$(fetch "https://api.purpurmc.org/v2/purpur" | paper_pick_version)
        [ -n "${version}" ] && version=$(hold_world_version "${version}")
    elif [ "${VERSION_REQ}" = "SNAPSHOT" ]; then
        version=$(fetch "https://api.purpurmc.org/v2/purpur" | jq -r '.versions[-1]')
    else
        version="${VERSION_REQ}"
    fi
    [ -n "${version}" ] || { log "Could not resolve purpur version"; return 1; }
    build=$(fetch "https://api.purpurmc.org/v2/purpur/${version}" | jq -r '.builds.latest')
    [ -n "${build}" ] && [ "${build}" != "null" ] \
        || { log "Could not resolve purpur build for ${version}"; return 1; }

    local jar_name="purpur-${version}-${build}.jar"
    url="https://api.purpurmc.org/v2/purpur/${version}/${build}/download"
    local cache="${SERVER_CACHE}/${jar_name}"

    if [ ! -f "${cache}" ]; then
        log "Downloading purpur ${version} build ${build}"
        fetch -o "${cache}.tmp" "${url}"
        mv "${cache}.tmp" "${cache}"
    else
        log "Using cached ${jar_name}"
    fi
    cp -f "${cache}" "${JAR_PATH}"
    write_meta "${version}" "${build}" "${url}"
}

download_vanilla() {
    local manifest version entry url_meta sha1 url jar_name cache
    manifest=$(fetch "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json")

    if [ "${VERSION_REQ}" = "LATEST" ]; then
        version=$(echo "${manifest}" | jq -r '.latest.release')
        version=$(hold_world_version "${version}")
    elif [ "${VERSION_REQ}" = "SNAPSHOT" ]; then
        version=$(echo "${manifest}" | jq -r '.latest.snapshot')
    else
        version="${VERSION_REQ}"
    fi
    [ -n "${version}" ] || { log "Could not resolve vanilla version"; return 1; }

    entry=$(echo "${manifest}" | jq -r --arg v "${version}" \
        '.versions[] | select(.id == $v) | .url')
    [ -n "${entry}" ] && [ "${entry}" != "null" ] \
        || { log "Vanilla version '${version}' not found"; return 1; }

    url_meta=$(fetch "${entry}")
    url=$(echo "${url_meta}" | jq -r '.downloads.server.url')
    sha1=$(echo "${url_meta}" | jq -r '.downloads.server.sha1')

    jar_name="minecraft_server.${version}.jar"
    cache="${SERVER_CACHE}/${jar_name}"

    if [ ! -f "${cache}" ] || ! echo "${sha1}  ${cache}" | sha1sum -c - >/dev/null 2>&1; then
        log "Downloading vanilla ${version}"
        fetch -o "${cache}.tmp" "${url}"
        mv "${cache}.tmp" "${cache}"
    else
        log "Using cached ${jar_name}"
    fi

    cp -f "${cache}" "${JAR_PATH}"
    write_meta "${version}" "${sha1}" "${url}"
}

download_fabric() {
    local game_ver loader_ver installer_ver url jar_name cache meta
    meta=$(fetch "https://meta.fabricmc.net/v2/versions")
    if [ "${VERSION_REQ}" = "LATEST" ] || [ "${VERSION_REQ}" = "SNAPSHOT" ]; then
        game_ver=$(echo "${meta}" | jq -r '[.game[] | select(.stable == true)][0].version')
        [ "${VERSION_REQ}" = "LATEST" ] && game_ver=$(hold_world_version "${game_ver}")
    else
        game_ver="${VERSION_REQ}"
    fi
    loader_ver=$(echo "${meta}" | jq -r '[.loader[] | select(.stable == true)][0].version')
    installer_ver=$(echo "${meta}" | jq -r '[.installer[] | select(.stable == true)][0].version')

    jar_name="fabric-server-mc.${game_ver}-loader.${loader_ver}-launcher.${installer_ver}.jar"
    url="https://meta.fabricmc.net/v2/versions/loader/${game_ver}/${loader_ver}/${installer_ver}/server/jar"
    cache="${SERVER_CACHE}/${jar_name}"

    if [ ! -f "${cache}" ]; then
        log "Downloading Fabric server (${game_ver} / loader ${loader_ver})"
        fetch -o "${cache}.tmp" "${url}"
        mv "${cache}.tmp" "${cache}"
    else
        log "Using cached ${jar_name}"
    fi
    cp -f "${cache}" "${JAR_PATH}"
    write_meta "${game_ver}" "${loader_ver}" "${url}"
}

forge_server_jar() {  # $1 = <version>-<build>
    ls "${MC_SERVER_DIR}/forge-$1.jar" "${MC_SERVER_DIR}/forge-$1-"*.jar 2>/dev/null \
        | grep -v installer | head -n 1 || true
}

download_forge() {
    # Forge ships an installer, not a server jar. The installer is run once
    # for every Forge build this world gets.
    local version promo url jar_name cache promo_json running
    # What this world runs, by the jar itself: the record used to name the
    # newest Forge while the first one installed went on running.
    running=$(readlink "${JAR_PATH}" 2>/dev/null \
        | sed -nE 's/^forge-([0-9][0-9.]*)-[0-9].*\.jar$/\1/p' || true)
    promo_json=$(fetch "https://files.minecraftforge.net/net/minecraftforge/forge/promotions_slim.json")

    if [ "${VERSION_REQ}" = "LATEST" ] || [ "${VERSION_REQ}" = "SNAPSHOT" ]; then
        # Pick the highest key like "1.21.1-recommended" (fallback to -latest)
        version=$(echo "${promo_json}" | jq -r \
            '.promos | to_entries | map(select(.key | endswith("-recommended"))) | .[-1].key' \
            | sed 's/-recommended$//')
        [ "${VERSION_REQ}" = "LATEST" ] && version=$(hold_world_version "${version}" "${running}")
    else
        version="${VERSION_REQ}"
    fi
    promo=$(echo "${promo_json}" | jq -r --arg v "${version}-recommended" \
        '.promos[$v] // empty')
    [ -z "${promo}" ] && promo=$(echo "${promo_json}" | jq -r --arg v "${version}-latest" \
        '.promos[$v] // empty')
    [ -n "${promo}" ] || { log "Could not resolve Forge build for ${version}"; return 1; }

    jar_name="forge-${version}-${promo}-installer.jar"
    url="https://maven.minecraftforge.net/net/minecraftforge/forge/${version}-${promo}/${jar_name}"
    cache="${SERVER_CACHE}/${jar_name}"

    if [ ! -f "${cache}" ]; then
        log "Downloading Forge installer ${version}-${promo}"
        fetch -o "${cache}.tmp" "${url}"
        mv "${cache}.tmp" "${cache}"
    fi

    # It produces the real server jar, forge-<version>-<build>-shim.jar or
    # without the ending, and the libraries.
    local real_jar
    real_jar=$(forge_server_jar "${version}-${promo}")
    if [ -z "${real_jar}" ]; then
        log "Running the Forge installer for ${version}-${promo}"
        cp -f "${cache}" "${MC_SERVER_DIR}/forge-installer.jar"
        ( cd "${MC_SERVER_DIR}" && java -jar forge-installer.jar --installServer ) >&2
        real_jar=$(forge_server_jar "${version}-${promo}")
    fi
    [ -n "${real_jar}" ] || { log "The installer of Forge ${version}-${promo} made no server jar that can be started here"; return 1; }
    ln -sf "$(basename "${real_jar}")" "${JAR_PATH}"
    write_meta "${version}" "${promo}" "${url}"
}

# ------------------------- dispatch -------------------------

main() {
    mkdir -p "${MC_SERVER_DIR}" "${SERVER_CACHE}"
    local installed_before
    installed_before=$(read_installed_version)
    log "Currently installed: ${installed_before} (request: ${SERVER_TYPE} ${VERSION_REQ})"

    case "${SERVER_TYPE}" in
        paper|folia|purpur|vanilla|fabric|forge) ;;
        *)
            log "Unsupported server_type: ${SERVER_TYPE}"
            exit 1
            ;;
    esac

    # A failed version check or download must not stop an add-on that already
    # has a working jar (#575: a transient Paper API failure at boot kept the
    # whole add-on down). The resolver runs in a subshell with errexit on, so
    # a failure anywhere in it ends the attempt, and this decides what that
    # means: boot the installed jar and try again at the next start, or, with
    # no jar at all, stop.
    local had_jar=0 rc=0
    [ -s "${JAR_PATH}" ] && had_jar=1
    # Forge's server.jar is a link to its own jar, and another server's would
    # be written through it.
    if [ "${SERVER_TYPE}" != "forge" ] && [ -L "${JAR_PATH}" ]; then
        [ "${had_jar}" -eq 0 ] || cp -f "${JAR_PATH}" "${JAR_PATH}.tmp"
        rm -f "${JAR_PATH}"
        [ "${had_jar}" -eq 0 ] || mv "${JAR_PATH}.tmp" "${JAR_PATH}"
    fi
    set +e
    (
        set -e
        case "${SERVER_TYPE}" in
            paper)   download_paper_like paper ;;
            folia)   download_paper_like folia ;;
            purpur)  download_purpur ;;
            vanilla) download_vanilla ;;
            fabric)  download_fabric ;;
            forge)   download_forge ;;
        esac
    )
    rc=$?
    set -e

    if [ "${rc}" -ne 0 ] || [ ! -s "${JAR_PATH}" ]; then
        local why level=WARNING
        why="$(fetch_why)"
        # An address of our own that is refused has moved, which no later try
        # puts right. One with the version in it that the household asked for
        # says only that there is no such version.
        if fetch_gone && [[ "$(fetch_answer 4)" != *"${VERSION_REQ}"* ]]; then level=ERROR; fi
        why="${why:-exit ${rc}}"
        if [ "${had_jar}" -eq 1 ] && [ -s "${JAR_PATH}" ]; then
            log "${level}: could not check for or download a new ${SERVER_TYPE} jar (${why}). Starting the installed jar (${installed_before}) instead; the update will be tried again at the next start."
            return 0
        fi
        log "ERROR: could not download a ${SERVER_TYPE} jar (${why}) and no server jar is installed, so the server cannot start. Check that the add-on can reach the internet, then restart it."
        exit 1
    fi
    local installed_after
    installed_after=$(read_installed_version)
    if [ "${installed_before}" != "${installed_after}" ] && [ "${installed_before}" != "none" ]; then
        log "Updated: ${installed_before} -> ${installed_after}"
    else
        log "Active: ${installed_after}"
    fi
    log "Installed $(basename "${JAR_PATH}") ($(du -h "${JAR_PATH}" | cut -f1))"
}

# Only run the downloader when executed directly — sourcing (e.g. from the
# test suite) just loads the resolver functions.
if [ "${BASH_SOURCE[0]}" = "${0}" ]; then
    main "$@"
fi
