#!/bin/bash
# ============================================================================
# Give back the disk space of world snapshots that are no longer kept.
#
# prune_snapshots.py takes a snapshot out of the history; its region files
# stay in the repository until git is told to drop what nothing refers to. The
# backup watcher runs this after a scheduled backup. At most once a day it
# drops what has been unused for more than a day, and at most once a week it
# packs the history as well, where a region file that changed a little takes
# only the change.
#
# It runs under the lock of backup.sh, so git never drops something a new
# snapshot is about to use. Packing a big history can take an hour on a small
# machine: whoever waits for the lock writes .backup.wanted, and packing stops
# there (the watcher runs this beside its own loop) and is tried again the next
# day.
# ============================================================================
set -o pipefail

MC_BACKUP_DIR="${MC_BACKUP_DIR:-/config/minecraft-backups}"
repo="${MC_BACKUP_DIR}/git"
wanted="${MC_BACKUP_DIR}/.backup.wanted"
log() { printf '[tidy-backups] %s\n' "$*"; }
size_mb() { du -sm "${repo}/.git" | cut -f1; }

[ -d "${repo}/.git" ] || exit 0
# $1 = file, $2 = minutes: whether the file was written less long ago.
within() { [ -n "$(find "$1" -mmin "-$2" 2>/dev/null)" ]; }
within "${repo}/.git/bruh-tidied" 1380 && exit 0

rm -f "${wanted}"
exec 9>>"${MC_BACKUP_DIR}/.backup.lock" || exit 1
! command -v flock >/dev/null 2>&1 || flock -n 9 || exit 0
touch "${repo}/.git/bruh-tidied"

# Runs git in its own process group and ends all of it when the lock is wanted.
run_git() {
    set -m
    # The three before it: a region file's best match is its own last version.
    nice git -C "${repo}" -c gc.auto=0 -c gc.packRefs=false -c pack.threads=1 -c pack.window=3 \
        -c pack.windowMemory=64m -c pack.deltaCacheSize=32m "$@" &
    local pid=$!
    set +m
    while kill -0 "${pid}" 2>/dev/null; do
        if [ -e "${wanted}" ]; then
            kill -TERM -- "-${pid}" 2>/dev/null
            wait "${pid}" 2>/dev/null
            log "Stopped: a backup or a restore is waiting. Trying again tomorrow."
            exit 0
        fi
        sleep 1
    done
    wait "${pid}"
}

before=$(size_mb)
run_git reflog expire --expire=1.day --expire-unreachable=1.day --all \
    && run_git prune --expire=1.day.ago \
    || { log "WARN: git could not tidy the snapshot history; it is left as it was"; exit 1; }

if ! within "${repo}/.git/bruh-packed" 9900; then
    # Half a pack from a run the app's stop ended.
    find "${repo}/.git/objects/pack" -maxdepth 1 -name '.tmp-*' -type f -delete
    # The packed history is written beside the old one before that goes.
    free=$(df -Pm "${repo}" | awk 'NR==2 {print $4}')
    if [ "${free:-0}" -gt $(( $(size_mb) + 512 )) ]; then
        if run_git gc --quiet --force --prune=1.day.ago; then
            touch "${repo}/.git/bruh-packed"
        else
            log "WARN: git could not pack the snapshot history; it is left as it was"
        fi
    else
        log "Not enough free disk space to pack the snapshot history (${free:-0} MB free)"
    fi
fi
log "Snapshot history: ${before} MB before, $(size_mb) MB now"
