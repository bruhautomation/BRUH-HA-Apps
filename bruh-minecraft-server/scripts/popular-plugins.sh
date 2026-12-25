#!/bin/bash
# ============================================================================
# popular-plugins.sh
# ----------------------------------------------------------------------------
# Read the `install_<name>` add-on options exported as `INSTALL_<NAME>`
# environment variables, resolve each enabled plugin to the latest stable
# Paper-compatible jar via the Modrinth API, and install them through the
# existing install-plugin.sh helper.
#
# Why Modrinth: it has a stable JSON API, all our curated plugins are
# published there, and `versions[].files[].url` resolves to a direct CDN
# download we can hand to curl without User-Agent gymnastics. Hangar (the
# Paper marketplace) and BukkitDev are an option for plugins not on
# Modrinth, but the curated set here is intentionally Modrinth-only so
# we have a single resolution path that's predictable and testable.
#
# The set is small on purpose. Browse marketplaces for anything not in
# the list and add it via the `plugins:` URL list:
#   - Modrinth: https://modrinth.com/plugins
#   - Hangar:   https://hangar.papermc.io
#   - SpigotMC: https://www.spigotmc.org/resources/categories/spigot.4/
# ============================================================================

set -uo pipefail

SCRIPTS_DIR="${SCRIPTS_DIR:-/opt/bruh-mc/scripts}"
# shellcheck source=fetch.sh
. "$(dirname "${BASH_SOURCE[0]}")/fetch.sh"

# What looking for a newer build of the jars $1 (one per line) came to, for the
# panel. A download that ran is written down by install-plugin.sh itself.
note_check() {
    local jar
    while IFS= read -r jar; do
        [ -z "${jar}" ] || python3 "${SCRIPTS_DIR}/note-check.py" "${jar}" "$2" "$3" || true
    done <<< "$1"
}

log()  { printf '[popular-plugins] %s\n' "$*" >&2; }
warn() { printf '[popular-plugins] WARN: %s\n' "$*" >&2; }

# ----------------------------------------------------------------------------
# Curated plugin -> Modrinth slug mapping. Add entries here as the curated
# list grows. Each `install_<key>: true` add-on option triggers an install
# of the corresponding slug. PLUGIN_ORDER is the order they are installed in
# (a plugin before what needs it); an associative array has none.
# ----------------------------------------------------------------------------
PLUGIN_ORDER=(essentialsx essentialsx_chat luckperms worldedit coreprotect
    griefprevention mcmmo chestsort veinminer spark viaversion viabackwards)
declare -A PLUGIN_SLUGS=(
    [essentialsx]="essentialsx"
    # NOTE: the chat module's Modrinth slug is essentialsx-chat-module —
    # "essentialsxchat" does not exist and 404s on every resolution.
    [essentialsx_chat]="essentialsx-chat-module"
    [luckperms]="luckperms"
    [worldedit]="worldedit"
    [coreprotect]="coreprotect"
    [griefprevention]="griefprevention"
    [chestsort]="chestsort"
    [veinminer]="veinminer"
    # ViaVersion bridges newer Java/Bedrock clients (e.g. 26.1) to an
    # older server (e.g. Paper 1.21.11) — the fix for "Outdated server!"
    # / "This server does not support Java Edition X.Y" kicks during
    # the gap between Mojang shipping a new MC release and Paper
    # publishing the matching build. ViaBackwards covers the reverse.
    [viaversion]="viaversion"
    [viabackwards]="viabackwards"
)

# Two that cannot come from Modrinth: it has no Bukkit build of spark, and its
# project called "mcmmo" is not mcMMO but somebody else's. What to do instead.
declare -A PLUGIN_ELSEWHERE=(
    [mcmmo]="mcMMO is not published on Modrinth. Put the address of its jar in the plugins: list"
    [spark]="spark comes with Paper and Purpur from Minecraft 1.21 on: run /spark. On an older server, put the address of its Bukkit jar in the plugins: list"
)

# Dependency map: enabling the key auto-enables the value. The user shouldn't
# need to remember that EssentialsX Chat is dead without EssentialsX, or that
# ViaBackwards refuses to load without ViaVersion.
declare -A PLUGIN_DEPS=(
    [essentialsx_chat]="essentialsx"
    [viabackwards]="viaversion"
)

# Auto-enable any plugin whose dependent is on. Logs a one-line notice the
# first time it kicks in so the operator knows why they got an "extra" plugin.
for dependent in "${!PLUGIN_DEPS[@]}"; do
    dep="${PLUGIN_DEPS[${dependent}]}"
    dependent_var="INSTALL_$(echo "${dependent}" | tr '[:lower:]' '[:upper:]')"
    dep_var="INSTALL_$(echo "${dep}" | tr '[:lower:]' '[:upper:]')"
    if [ "${!dependent_var:-false}" = "true" ] && [ "${!dep_var:-false}" != "true" ]; then
        log "Auto-enabling ${dep} (required by ${dependent})"
        printf -v "${dep_var}" '%s' "true"
        export "${dep_var?}"
    fi
done

# The names a plugin's jar can start with (case-insensitive), to find the one
# that is there. The name has to end there: "essentialsx" is not
# EssentialsXChat. install_plugin.sh has already run before us, so any
# user-listed jars are on disk in plugins/.
declare -A PLUGIN_PATTERNS=(
    [essentialsx]="essentialsx essentials"
    [essentialsx_chat]="essentialsxchat"
    [luckperms]="luckperms"
    [worldedit]="worldedit"
    [coreprotect]="coreprotect"
    [griefprevention]="griefprevention"
    [mcmmo]="mcmmo"
    [chestsort]="chestsort"
    [veinminer]="veinminer"
    [spark]="spark"
    [viaversion]="viaversion"
    [viabackwards]="viabackwards"
)

PLUGINS_DIR="${PLUGINS_DIR:-${MC_SERVER_DIR:-/config/minecraft}/plugins}"

# The jars in PLUGINS_DIR that match any of the `$1`-listed patterns, one per
# line, those the panel turned off (`.jar.disabled`) too.
present_jars() {
    local pat
    [ -d "${PLUGINS_DIR}" ] || return 0
    for pat in $1; do
        # shellcheck disable=SC2010
        ls "${PLUGINS_DIR}" 2>/dev/null | grep -i -E "^${pat}([^a-z].*)?\.jar(\.disabled)?$"
    done | sort -u
}

# Whether somebody chose this jar: it comes from the `plugins:` option
# (PLUGIN_LIST, its JSON), which run.sh has just looked at, or from the panel's
# Add-ons tab, which updates it.
from_plugin_list() {
    local names
    names=$(printf '%s' "${PLUGIN_LIST:-[]}" | jq -r '.[]
            | if type == "string" then {url: .} else . end
            | (if (.name // "") != "" then .name else ((.url // "") | split("?")[0] | split("/")[-1]) end)
            | if endswith(".jar") then . else . + ".jar" end' 2>/dev/null)
    grep -Fxq -- "$1" <<< "${names}"
}
from_addons_tab() {
    local names
    names=$(jq -r '.. | objects | .file? // empty | strings' \
        "${MC_SERVER_DIR:-/config/minecraft}/.bruh-addons.json" 2>/dev/null)
    grep -Fxq -- "$1" <<< "${names}"
}

# Loader filter: prefer Paper-family loaders. Modrinth tags vary, so we
# accept any of paper/spigot/purpur/folia. The API supports facets but
# its loader-filter syntax is finicky in shell quoting; instead we filter
# client-side from the unfiltered version list, which is also more
# resilient to Modrinth schema tweaks.
PAPER_LOADERS_REGEX='^(paper|spigot|purpur|folia)$'

# A project may publish a Paper jar and a Spigot jar of one release, seconds
# apart and in either order. The first loader here that one of them lists
# decides, as in the panel's browser (pick_version in panel/addons.py).
case "${SERVER_TYPE:-paper}" in
    purpur) LOADER_ORDER="purpur paper spigot" ;;
    folia)  LOADER_ORDER="folia paper spigot" ;;
    *)      LOADER_ORDER="paper purpur spigot" ;;
esac
# The release a build belongs to: its version number without the loader's name
# in it ("2.0-paper" and "2.0-spigot" are 2.0).
JQ_RELEASE='def release: (.version_number // "") | ascii_downcase
    | gsub("(^|(?<=[-+_. ]))(paper|purpur|folia|spigot|bukkit|fabric|forge)([-+_. ]|$)"; "")
    | sub("[-+_. ]+$"; "");'

# The Minecraft version the installed server.jar actually runs, written by
# download-server.sh (which runs before us). Resolution MUST filter on it:
# Modrinth lists versions newest-first, so the unfiltered pick on e.g. a
# 1.20.1 server is a jar built for the current MC release, which Paper then
# refuses to load ("Unsupported API version 1.21.4").
SERVER_META="${SERVER_META:-${MC_SERVER_DIR:-/config/minecraft}/.server-meta.json}"
MC_GAME_VERSION=""
if [ -f "${SERVER_META}" ]; then
    MC_GAME_VERSION=$(jq -r '.version // empty' < "${SERVER_META}" 2>/dev/null) || MC_GAME_VERSION=""
fi
if [ -n "${MC_GAME_VERSION}" ]; then
    log "Filtering plugin builds for Minecraft ${MC_GAME_VERSION}"
else
    warn "Server version unknown (no ${SERVER_META}); installing latest plugin builds unfiltered"
fi

VERSIONS=""  # what Modrinth lists for the last plugin asked for, newest first
resolve_url() {  # sets VERSIONS and URL, or UNRESOLVED ("result:why" for note_check)
    local slug="$1"
    local versions
    VERSIONS="" URL="" UNRESOLVED="failed:Modrinth did not answer"
    versions=$(fetch --retry 0 --max-time 30 \
        "https://api.modrinth.com/v2/project/${slug}/version") || {
        # A project that is gone needs its new name in the list above.
        local level=WARN
        ! fetch_gone || level=ERROR
        log "${level}: could not look up ${slug} ($(fetch_why))"
        return 1
    }

    # Pick the first version that lists at least one Paper-family loader,
    # supports the server's MC version (when known), AND has a primary file
    # with a URL. Prefer release-channel builds over alpha/beta when any
    # release matches, and of that release's builds the one for this server.
    # .files[] is sorted by Modrinth with the primary jar first, so .files[0]
    # is the right pick.
    local url
    url=$(printf '%s' "${versions}" | jq -r --arg order "${LOADER_ORDER}" \
        --arg loaders "${PAPER_LOADERS_REGEX}" --arg mc "${MC_GAME_VERSION}" "${JQ_RELEASE}"'
        [ .[] | select(any(.loaders[]; test($loaders)))
              | select($mc == "" or (.game_versions | index($mc))) ]
        | (map(select(.version_type == "release"))) as $releases
        | (if ($releases | length) > 0 then $releases else . end)
        | (.[0] // {} | release) as $release
        | (map(select($release != "" and release == $release)) as $same
           | if ($same | length) > 0 then $same else .[:1] end)
        | min_by(.loaders as $has | $order | split(" ")
                 | map(. as $name | $has | index($name) != null) | index(true) // 99)
        | .files[0].url // empty
    ')
    if [ -z "${url}" ] && [ -n "${MC_GAME_VERSION}" ]; then
        # Distinguish "no compatible build" from a lookup failure so the
        # operator knows the plugin exists but doesn't support this server.
        warn "No build of ${slug} supports Minecraft ${MC_GAME_VERSION}; not installing an incompatible jar"
        UNRESOLVED="kept:there is no newer build for Minecraft ${MC_GAME_VERSION}"
        return 1
    fi
    VERSIONS="${versions}" URL="${url}"
}

# Whether the jar `$1` is a build that Modrinth lists as older than URL's, or
# another build of the same release (URL's is the one for this server).
is_replaced_by_url() {
    printf '%s' "${VERSIONS}" | jq -e --arg old "$1" --arg url "${URL}" "${JQ_RELEASE}"'
        [.[].files[0].url // ""] as $urls
        | map(release) as $releases
        | ($urls | map(split("/")[-1]) | index($old)) as $o
        | ($urls | index($url)) as $n
        | $o != null and ($o > $n
            or ($releases[$n] != "" and $releases[$o] == $releases[$n]))' >/dev/null 2>&1
}

# ----------------------------------------------------------------------------
# Iterate the curated list. For each enabled plugin, resolve a URL and
# hand it to install-plugin.sh (which handles If-Modified-Since caching,
# ZIP-magic-byte validation, etc.). Per-plugin failures are logged but
# never abort the loop — same posture as the existing `plugins:` list
# install path in run.sh.
# ----------------------------------------------------------------------------
installed=0
skipped=0
failed=0

for name in "${PLUGIN_ORDER[@]}"; do
    var="INSTALL_$(echo "${name}" | tr '[:lower:]' '[:upper:]')"
    enabled="${!var:-false}"

    # The jar that is there already. One that somebody chose stays as it is,
    # and so does one turned off in the panel; one that this script put there
    # is brought up to date.
    have=$(present_jars "${PLUGIN_PATTERNS[${name}]:-${name}}")
    keep="" why=""
    while IFS= read -r jar; do
        [ -n "${jar}" ] || continue
        case "${jar}" in *.disabled) keep="${jar} is turned off in the panel"; continue ;; esac
        if from_plugin_list "${jar}"; then
            keep="${jar} comes from the plugins: list" why=""
        elif from_addons_tab "${jar}"; then
            keep="${jar} comes from the Add-ons tab" why="it was added in the browser, which updates it"
        fi
    done <<< "${have}"
    if [ -z "${keep}" ] && [ "$(printf '%s\n' "${have}" | wc -l)" -gt 1 ]; then
        keep="there is more than one jar of it in plugins/" why="there is more than one file of it"
    fi
    [ -z "${why}" ] || note_check "${have}" kept "${why}"
    if [ "${enabled}" != "true" ]; then
        [ -n "${keep}" ] || note_check "${have}" kept "its switch is off in Configuration"
        skipped=$((skipped + 1))
        continue
    fi
    if [ -n "${keep}" ]; then
        log "Leaving ${name} as it is: ${keep}"
        skipped=$((skipped + 1))
        continue
    fi

    slug="${PLUGIN_SLUGS[${name}]:-}"
    if [ -z "${slug}" ]; then
        [ -n "${have}" ] || warn "install_${name}: ${PLUGIN_ELSEWHERE[${name}]}"
        skipped=$((skipped + 1))
        continue
    fi
    log "Resolving ${name} (modrinth: ${slug})"

    resolve_url "${slug}"
    if [ -z "${URL}" ]; then
        warn "Could not resolve a Paper-compatible jar for ${name}; ${have:+keeping }${have:-skipping}"
        note_check "${have}" "${UNRESOLVED%%:*}" "${UNRESOLVED#*:}"
        failed=$((failed + 1))
        continue
    fi

    newest=$(basename "${URL%%\?*}")
    if [ -n "${have}" ] && [ "${have}" != "${newest}" ] && ! is_replaced_by_url "${have}"; then
        log "Leaving ${name} as it is: ${have} is not an older build from Modrinth"
        note_check "${have}" kept "Modrinth does not list this file as an older build"
        skipped=$((skipped + 1))
        continue
    fi

    if OWN_ADDRESS=1 "${SCRIPTS_DIR}/install-plugin.sh" "${URL}" ""; then
        installed=$((installed + 1))
        if [ -n "${have}" ] && [ "${have}" != "${newest}" ] && [ -s "${PLUGINS_DIR}/${newest}" ]; then
            rm -f "${PLUGINS_DIR:?}/${have}"
            log "Updated ${name}: ${have} -> ${newest}"
        fi
    else
        warn "${name} install failed — continuing"
        note_check "${have}" failed "the download did not finish"
        failed=$((failed + 1))
    fi
done

log "Done: ${installed} installed, ${skipped} skipped, ${failed} failed"
exit 0
