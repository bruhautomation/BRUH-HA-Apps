#!/bin/bash
# ============================================================================
# install-plugin.sh <url> [name]
# ----------------------------------------------------------------------------
# Downloads a plugin jar to /config/minecraft/plugins/. Skips unchanged files
# by ETag/size. Only meaningful for Paper / Purpur / Folia / Spigot-like servers.
#
# Failure policy: exits 1 on bad URL / download failure, but the caller in
# run.sh (install_plugins) MUST isolate the failure so the whole add-on
# doesn't crash just because one plugin URL 404'd. See 1.2.5 changelog.
# With OWN_ADDRESS=1 the add-on chose the address itself (popular-plugins.sh),
# and one that is refused is logged as an error: it has moved. Any other is the
# household's own, from the `plugins:` list or the panel.
# ============================================================================

set -uo pipefail
# shellcheck source=fetch.sh
. "$(dirname "${BASH_SOURCE[0]}")/fetch.sh"

URL="${1:-}"
NAME="${2:-}"

if [ -z "${URL}" ] || [ "${URL}" = "null" ]; then
    echo "[install-plugin] url required (got empty/null)" >&2
    exit 1
fi
case "${URL}" in
    http://*|https://*) ;;
    *)
        echo "[install-plugin] refusing non-http(s) URL: ${URL}" >&2
        exit 1
        ;;
esac

PLUGINS_DIR="${MC_SERVER_DIR:-/config/minecraft}/plugins"
mkdir -p "${PLUGINS_DIR}"

# The name the address itself ends in, under which a jar with a `name` of its
# own used to be saved.
URL_NAME="$(basename "${URL%%\?*}")"
URL_NAME="${URL_NAME%.jar}.jar"
if [ -z "${NAME}" ] || [ "${NAME}" = "null" ]; then
    NAME="${URL_NAME}"
fi
NAME="${NAME%.jar}.jar"

# Reject anything that could escape PLUGINS_DIR. The panel's install-by-URL
# endpoint already strips `/` and `..` but `run.sh` calls us with names from
# the user's `plugins:` config too, and a malformed entry shouldn't be able
# to write outside plugins/.
case "${NAME}" in
    */*|*..*|.*|"")
        echo "[install-plugin] refusing unsafe jar name: ${NAME}" >&2
        exit 2
        ;;
esac
if ! printf '%s' "${NAME}" | grep -Eq '^[A-Za-z0-9._-]+\.jar$'; then
    echo "[install-plugin] refusing jar name with disallowed chars: ${NAME}" >&2
    exit 2
fi

DEST="${PLUGINS_DIR}/${NAME}"
TMP="${DEST}.tmp"

# What this came to, for the panel (note-check.py).
note_check() {
    python3 "$(dirname "${BASH_SOURCE[0]}")/note-check.py" "${NAME}" "$@" || true
}

# Turned off from the panel's Add-ons list (renamed to NAME.disabled): it stays
# off, so a restart never brings back a plugin the owner switched off.
if [ -f "${DEST}.disabled" ] || { [ ! -f "${DEST}" ] && [ -f "${PLUGINS_DIR}/${URL_NAME}.disabled" ]; }; then
    echo "[install-plugin] ${NAME} is turned off in the panel; leaving it off"
    exit 0
fi

echo "[install-plugin] fetching ${NAME} from ${URL}"

# --max-time caps each try at 60s so a dead URL can't hang startup.
# --location follows redirects (GitHub release "latest" URLs in particular).
# --remote-time preserves mtime; -z does If-Modified-Since so we don't
# re-download on every start.
if fetch --max-time 60 --remote-time -z "${DEST}" -o "${TMP}" "${URL}"; then
    if [ -s "${TMP}" ]; then
        # Reject HTML bodies that curl -f didn't catch (e.g. 200 OK
        # rate-limit pages from GitHub). A valid jar starts with "PK"
        # (ZIP signature).
        if ! head -c 2 "${TMP}" 2>/dev/null | grep -q 'PK'; then
            echo "[install-plugin] ${NAME} download isn't a valid jar (got HTML/error body) — discarding" >&2
            rm -f "${TMP}"
            note_check failed "the download was not a plugin"
            exit 1
        fi
        # Not every host answers "not modified": the same file came again.
        if cmp -s "${TMP}" "${DEST}"; then result=current; else result=updated; fi
        mv -f "${TMP}" "${DEST}"
        chown minecraft:minecraft "${DEST}" 2>/dev/null || true
        echo "[install-plugin] installed ${NAME}"
        note_check "${result}"
    else
        rm -f "${TMP}"
        echo "[install-plugin] ${NAME} up-to-date"
        note_check current
    fi
    if [ "${URL_NAME}" != "${NAME}" ] && cmp -s "${DEST}" "${PLUGINS_DIR}/${URL_NAME}"; then
        rm -f "${PLUGINS_DIR:?}/${URL_NAME}"
        echo "[install-plugin] removed ${URL_NAME}, the same jar under its old name"
    fi
else
    rm -f "${TMP}"
    level=WARN stays=""
    if [ "${OWN_ADDRESS:-}" = "1" ] && fetch_gone; then level=ERROR; fi
    [ ! -s "${DEST}" ] || stays="; the installed one stays"
    echo "[install-plugin] ${level}: could not fetch ${NAME} ($(fetch_why))${stays}" >&2
    note_check failed "the download did not finish"
    exit 1
fi
