#!/bin/bash
# Periodically invoke backup.sh on a fixed interval.
# The interval is read once at start — change the add-on option and restart
# the add-on to take effect.

set -o pipefail

SCRIPTS_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" &> /dev/null && pwd)"
INTERVAL_MIN="${BACKUP_INTERVAL_MINUTES:-60}"
SLEEP_SEC=$(( INTERVAL_MIN * 60 ))
MC_BACKUP_DIR="${MC_BACKUP_DIR:-/config/minecraft-backups}"

# When the newest backup was made, as seconds since 1970; 0 for none.
newest_backup() {
    if [ "${BACKUP_USE_GIT:-true}" = "true" ]; then
        git -C "${MC_BACKUP_DIR}/git" log -1 --format=%ct 2>/dev/null || echo 0
    else
        stat -c %Y "${MC_BACKUP_DIR}"/archives/world-*.tar.gz 2>/dev/null | sort -n | tail -n 1 | grep . || echo 0
    fi
}

# The first one is due an interval after the newest backup, not after this
# start, or an app that restarts every day would never make a daily one. Ten
# minutes at least, so the server is online first.
first=$(( $(newest_backup) + SLEEP_SEC - $(date +%s) ))
[ "${first}" -ge 600 ] || first=600
[ "${first}" -le "${SLEEP_SEC}" ] || first="${SLEEP_SEC}"
sleep "${first}"

while true; do
    if BACKUP_KIND=scheduled "${SCRIPTS_DIR}/backup.sh"; then
        # Beside this loop: packing a big history can outlast the interval,
        # and the next backup is then due and ends it.
        "${SCRIPTS_DIR}/tidy-backups.sh" &
    else
        echo "[backup-watcher] backup failed" >&2
    fi
    sleep "${SLEEP_SEC}"
done
