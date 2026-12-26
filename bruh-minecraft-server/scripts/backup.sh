#!/bin/bash
# ============================================================================
# backup.sh
# ----------------------------------------------------------------------------
# Create a single backup of the active world set.
#
# It holds the world folders and, in _extras, the settings of the plugins and
# mods, the scripts and what the panel keeps about the world
# (scripts/world_extras.py). The jars and the plugins' databases are not in it.
#
# Modes:
#   * git   — commits the worlds to a bare-ish git repo at /config/minecraft-backups/git
#             Enables fast incremental diffs and easy restores (git log / git checkout).
#   * tar   — writes a timestamped .tar.gz into /config/minecraft-backups/archives/
#
# Always:
#   * Calls save-off + save-all flush before copying so worlds are consistent.
#   * Calls save-on afterwards so the server resumes saving.
#   * Prunes past BACKUP_KEEP_COUNT (never on a before-a-restore backup):
#     old archives in tar mode; in git mode the older the thinner, down to one
#     a week (scripts/prune_snapshots.py).
# ============================================================================

set -o pipefail

MC_SERVER_DIR="${MC_SERVER_DIR:-/config/minecraft}"
MC_BACKUP_DIR="${MC_BACKUP_DIR:-/config/minecraft-backups}"
BACKUP_USE_GIT="${BACKUP_USE_GIT:-true}"
BACKUP_KEEP_COUNT="${BACKUP_KEEP_COUNT:-48}"
# level-name is a per-world server.properties setting now (no global env), so
# read it from the active world's file to find the right world dirs to snapshot.
LEVEL_NAME=$(grep -E '^level-name=' "${MC_SERVER_DIR}/server.properties" 2>/dev/null | head -n 1 | cut -d= -f2-)
LEVEL_NAME="${LEVEL_NAME:-world}"
SCRIPTS_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" &> /dev/null && pwd)"

TIMESTAMP=$(date -u +"%Y-%m-%dT%H-%M-%SZ")
LOG_PREFIX="[backup ${TIMESTAMP}]"
log() { printf '%s %s\n' "${LOG_PREFIX}" "$*"; }

# The copy tool a git-mode backup needs. 1.x images shipped without rsync, the
# copy step failed on every run, and the backup still said it was done (#570),
# so the tool is checked before anything is flushed or copied, and the check is
# also run once at add-on start (`backup.sh --check`).
copy_tool_ok() {
    if [ "${BACKUP_USE_GIT}" = "true" ]; then
        if ! command -v rsync >/dev/null 2>&1; then
            log "ERROR: rsync is not installed in this add-on image, so world backups cannot copy the world. Update the add-on or reinstall it."
            return 1
        fi
        if ! command -v git >/dev/null 2>&1; then
            log "ERROR: git is not installed in this add-on image, so world backups cannot be stored."
            return 1
        fi
    elif ! command -v tar >/dev/null 2>&1; then
        log "ERROR: tar is not installed in this add-on image, so world backups cannot be written."
        return 1
    fi
    return 0
}

if [ "${1:-}" = "--check" ]; then
    if copy_tool_ok; then
        if [ "${BACKUP_USE_GIT}" = "true" ]; then
            log "Backup self-check passed: rsync and git are available"
        else
            log "Backup self-check passed: tar is available"
        fi
        exit 0
    fi
    exit 1
fi

if [ ! -d "${MC_SERVER_DIR}" ]; then
    log "Server dir missing; nothing to back up"
    exit 0
fi

# Ask the running server to flush worlds to disk (best-effort).
rcon_flush() {
    python3 "${SCRIPTS_DIR}/rcon.py" "save-off"  >/dev/null 2>&1 || true
    python3 "${SCRIPTS_DIR}/rcon.py" "save-all flush" >/dev/null 2>&1 || true
    sleep 2
}
rcon_resume() {
    python3 "${SCRIPTS_DIR}/rcon.py" "save-on" >/dev/null 2>&1 || true
}

# One backup at a time, and none while the panel restores or renames the world
# (it takes the same lock): two at once failed on git's own lock, and the first
# to finish switched saving back on under the other.
take_lock() {
    command -v flock >/dev/null 2>&1 || return 0
    mkdir -p "${MC_BACKUP_DIR}"
    exec 9>>"${MC_BACKUP_DIR}/.backup.lock" || return 1
    flock -n 9 && return 0
    log "Waiting for the backup or restore that is running"
    touch "${MC_BACKUP_DIR}/.backup.wanted"  # tidy-backups.sh lets go at once
    flock 9
}

# Copies what a backup holds beside the world into $1/_extras. Without it the
# world is still a backup, so a failure is said and leaves an older copy out;
# but a restore is about to replace these, so then it is no backup.
HOLDS=""
copy_extras() {
    HOLDS="world"
    if python3 "${SCRIPTS_DIR}/world_extras.py" "${MC_SERVER_DIR}" "$1/_extras" >/dev/null; then
        HOLDS="world, settings and records"
        return 0
    fi
    rm -rf "$1/_extras"
    if [ "${BACKUP_KIND:-}" = "before a restore" ]; then
        log "ERROR: plugin settings, scripts and characters could not be copied"
        return 1
    fi
    log "WARN: plugin settings, scripts and characters could not be copied, so this backup holds only the world"
}

backup_worlds_git() {
    local repo="${MC_BACKUP_DIR}/git"
    mkdir -p "${repo}"
    # Under the lock no git of ours is running, so a lock file in here was left
    # by one that was killed (the app stopped, a power cut) and would fail
    # every backup from now on.
    if [ -d "${repo}/.git" ]; then
        find "${repo}/.git" -maxdepth 1 -name '*.lock' -type f -delete
        [ ! -d "${repo}/.git/refs" ] || find "${repo}/.git/refs" -name '*.lock' -type f -delete
    fi
    if [ ! -d "${repo}/.git" ]; then
        log "Initialising git repo at ${repo}"
        git -C "${repo}" init -q
        git -C "${repo}" config user.email "bruh-minecraft@homeassistant.local"
        git -C "${repo}" config user.name  "BRUH Minecraft"
        git -C "${repo}" config gc.auto    0
        {
            echo "*.log"
            echo "cache/"
            echo "logs/"
            echo "crash-reports/"
            echo "*.pid"
            echo "*.lock"
            echo "session.lock"
        } > "${repo}/.gitignore"
    fi

    # Copy live worlds (and critical config) into the repo with rsync. A world
    # that was not copied is a failed backup, never a done one.
    if [ ! -d "${MC_SERVER_DIR}/${LEVEL_NAME}" ]; then
        log "ERROR: there is no world folder '${LEVEL_NAME}' in ${MC_SERVER_DIR}, so there is nothing to back up"
        return 1
    fi
    local worlds=( "${LEVEL_NAME}" "${LEVEL_NAME}_nether" "${LEVEL_NAME}_the_end" )
    for w in "${worlds[@]}"; do
        [ -d "${MC_SERVER_DIR}/${w}" ] || continue
        if ! rsync -a --delete \
                --exclude='session.lock' \
                --exclude='*.lock' \
                "${MC_SERVER_DIR}/${w}/" "${repo}/${w}/"; then
            log "ERROR: copying world '${w}' failed, so this backup does not hold it"
            return 1
        fi
        if [ -f "${MC_SERVER_DIR}/${w}/level.dat" ] && [ ! -f "${repo}/${w}/level.dat" ]; then
            log "ERROR: level.dat of '${w}' is missing from the copy, so this backup does not hold it"
            return 1
        fi
    done

    # A folder the world no longer has (its name before a rename, a nether a
    # newer Minecraft moved into the world) is not part of this snapshot; the
    # earlier ones still hold it. A level-name with a slash is left alone.
    case "${LEVEL_NAME}" in
        */*) ;;
        *)
            local d name
            for d in "${repo}"/*/; do
                name=$(basename "${d}")
                case "${name}" in
                    _config|_extras|"${LEVEL_NAME}") continue ;;
                    "${LEVEL_NAME}_nether"|"${LEVEL_NAME}_the_end")
                        [ -d "${MC_SERVER_DIR}/${name}" ] && continue ;;
                esac
                rm -rf "${repo:?}/${name:?}"
            done ;;
    esac

    for f in server.properties ops.json whitelist.json banned-players.json banned-ips.json bukkit.yml spigot.yml paper-global.yml; do
        [ -f "${MC_SERVER_DIR}/${f}" ] || continue
        mkdir -p "${repo}/_config"
        if [ "${f}" = server.properties ]; then
            # Passwords stay out of the history; the start writes them again.
            grep -vE '^(rcon\.password|management-server-secret)=' "${MC_SERVER_DIR}/${f}" > "${repo}/_config/${f}"
        else
            cp -f "${MC_SERVER_DIR}/${f}" "${repo}/_config/${f}"
        fi
    done

    copy_extras "${repo}" || return 1

    if ! git -C "${repo}" add -A; then
        log "ERROR: could not stage the copied world in the backup repository"
        return 1
    fi
    # The journal gets a line each time the world is saved, so by itself it is
    # no reason for a snapshot; it goes into the next one.
    if git -C "${repo}" diff --cached --quiet -- . ':(exclude)_extras/.bruh-world/journal'; then
        log "No changes to commit"
        return 0
    fi
    # What the Backups tab shows beside each snapshot: who was on (when the
    # server answered) and how big the world was.
    local list_reply count names size details
    list_reply=$(python3 "${SCRIPTS_DIR}/rcon.py" "list" 2>/dev/null || echo "")
    count=$(player_count_of "${list_reply}")
    names=$(player_names_of "${list_reply}")
    size=$(cd "${MC_SERVER_DIR}" && du -scb -- "${worlds[@]}" 2>/dev/null | tail -n1 | cut -f1)
    details="Kind: ${BACKUP_KIND:-manual}
Holds: ${HOLDS}
Players online at backup: ${count}"
    [ -n "${count}" ] && [ "${count}" != "0" ] && [ -n "${names}" ] && details="${details}
Players online names: ${names}"
    [ -n "${size}" ] && details="${details}
World size: ${size}"
    # Before a companion change: what it was, and the job it is a part of.
    [ -n "${BACKUP_CHANGE:-}" ] && details="${details}
Change: ${BACKUP_CHANGE}"
    [ -n "${BACKUP_JOB:-}" ] && details="${details}
Job: ${BACKUP_JOB}"
    if ! git -C "${repo}" commit -q -m "backup ${TIMESTAMP}" -m "${details}"; then
        log "ERROR: could not commit the snapshot to the backup repository"
        return 1
    fi
    log "Committed snapshot $(git -C "${repo}" rev-parse --short HEAD)"
}

# Thin the snapshot history (#2002). The old prune here moved refs/heads/main
# to the first snapshot ever taken (and did nothing on a `master` repository).
# prune_snapshots.py keeps the newest BACKUP_KEEP_COUNT and thins what is older
# than two days, on whatever branch the repository uses, and moves the branch
# only once the rewritten newest snapshot is the same world. A prune that
# fails leaves history as it was; the backup still counts.
prune_git() {
    local repo="${MC_BACKUP_DIR}/git"
    [ -d "${repo}/.git" ] || return 0
    python3 "${SCRIPTS_DIR}/prune_snapshots.py" --repo "${repo}" --keep "${BACKUP_KEEP_COUNT}" 2>&1 \
        | while IFS= read -r line; do log "${line}"; done
    return 0
}

backup_worlds_tar() {
    local archives="${MC_BACKUP_DIR}/archives"
    mkdir -p "${archives}"
    local out="${archives}/world-${TIMESTAMP}.tar.gz"
    log "Writing archive ${out}"

    local worlds=()
    for w in "${LEVEL_NAME}" "${LEVEL_NAME}_nether" "${LEVEL_NAME}_the_end"; do
        [ -d "${MC_SERVER_DIR}/${w}" ] && worlds+=( "${w}" )
    done
    [ "${#worlds[@]}" -gt 0 ] || { log "ERROR: no world folder found in ${MC_SERVER_DIR}, so there is nothing to back up"; return 1; }

    # Under another name until it is whole: a half-written archive (the app
    # stopped, the disk full) was listed as a backup to restore.
    rm -rf "${archives}"/world-*.tar.gz.part "${archives}/.extras"
    mkdir -p "${archives}/.extras"
    if ! copy_extras "${archives}/.extras"; then
        rm -rf "${archives}/.extras"
        return 1
    fi
    # First in the archive, where the panel looks to say what it holds.
    local extras=()
    [ ! -d "${archives}/.extras/_extras" ] || extras=( -C "${archives}/.extras" _extras )
    local rc=0
    tar -czf "${out}.part" "${extras[@]}" -C "${MC_SERVER_DIR}" "${worlds[@]}" \
        && mv "${out}.part" "${out}" || rc=1
    rm -rf "${archives}/.extras"
    if [ "${rc}" -ne 0 ]; then
        log "ERROR: writing the archive failed, so this backup does not hold the world"
        rm -f "${out}.part"
        return 1
    fi
    log "Archive size $(du -h "${out}" | cut -f1)"
}

prune_tar() {
    local archives="${MC_BACKUP_DIR}/archives"
    mapfile -t all_archives < <(ls -1t "${archives}"/world-*.tar.gz 2>/dev/null || true)
    local keep="${BACKUP_KEEP_COUNT}"
    if [ "${#all_archives[@]}" -gt "${keep}" ]; then
        for old in "${all_archives[@]:${keep}}"; do
            log "Pruning $(basename "${old}")"
            rm -f "${old}"
        done
    fi
}

# The server's `list` reply: "There are 2 of a max of 20 players online: A, B".
player_count_of() {
    echo "$1" | grep -oE 'There are [0-9]+' | awk '{print $3}' | head -n1
}
# The names after "online:", each a plain player name (a Bedrock one starts
# with "."), comma separated; anything else in the reply is left out.
player_names_of() {
    echo "$1" | head -n1 | sed -n 's/^.*online:[[:space:]]*//p' | tr ',' '\n' \
        | sed 's/^[[:space:]]*//; s/[[:space:]]*$//' | grep -E '^[A-Za-z0-9_.*]{1,16}$' \
        | head -n 100 | paste -sd ',' - | sed 's/,/, /g'
}

main() {
    # Check the tool before save-off, so a missing one never leaves saving off.
    copy_tool_ok || return 1
    take_lock || { log "ERROR: could not write in ${MC_BACKUP_DIR}"; log "Backup FAILED"; return 1; }
    rcon_flush
    local rc=0
    if [ "${BACKUP_USE_GIT}" = "true" ]; then
        backup_worlds_git || rc=$?
    else
        backup_worlds_tar || rc=$?
    fi
    rcon_resume
    if [ "${rc}" -ne 0 ]; then
        log "Backup FAILED"
        return "${rc}"
    fi
    # After saving is back on, so a long prune never holds the world unsaved.
    # Never before a restore: the snapshot being restored must still be there.
    if [ "${BACKUP_KIND:-manual}" != "before a restore" ]; then
        if [ "${BACKUP_USE_GIT}" = "true" ]; then
            prune_git
        else
            prune_tar
        fi
    fi
    return 0
}

main
exit $?
