#!/bin/bash

# brain-as-claude — run one command as the `claude` user, signed in.
#
#     bash /opt/scripts/brain-as-claude.sh <command> [args…]
#
# A sign-in saved in the panel is in /data/secrets, which only root reads.
# The memory and study daemons used to run as `claude` from the start, so an
# API key or a pasted token never reached them and every pass ended signed
# out. Their loops run as root now and make each pass through this: the pass
# gets the sign-in as it is at that moment, in its environment and never as
# a copy on disk, and the files it writes are still the claude user's.
#
# Not root (a checkout, a terminal) is the command as it stands.

set -uo pipefail

if [ "$(id -u)" = "0" ] && command -v su-exec > /dev/null 2>&1; then
    auth_lib="${BRAIN_AUTH_LIB:-/opt/scripts/brain-auth-env.sh}"
    if [ -r "$auth_lib" ]; then
        # shellcheck disable=SC1090
        . "$auth_lib"
        # claude-run asks the same question again further down, as a user
        # who cannot read the panel's store.
        export BRAIN_AUTH_RESOLVED=1
    fi
    exec su-exec claude "$@"
fi
exec "$@"
