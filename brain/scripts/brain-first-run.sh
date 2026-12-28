#!/bin/bash

# Claude Code's first run asks how to sign in even when it was handed a
# working token, and that question reads as "you are not signed in". A house
# that signed in with a token has answered it, so claude-run marks the first
# run as done before it opens Claude Code on a terminal.
#
# Nothing is marked without a token: an account sign-in is one the first run
# finds for itself, and a signed-out house should be asked.

set -uo pipefail

[ -n "${CLAUDE_CODE_OAUTH_TOKEN:-}${ANTHROPIC_API_KEY:-}" ] || exit 0

state="${CLAUDE_CONFIG_DIR:-${HOME:-/data/home}/.claude}/.claude.json"
jq -e '.hasCompletedOnboarding == true' "$state" >/dev/null 2>&1 && exit 0

marked=$(mktemp "${state}.XXXXXX" 2>/dev/null) || exit 0
if [ -s "$state" ]; then cat "$state"; else echo '{}'; fi \
    | jq '.hasCompletedOnboarding = true' > "$marked" 2>/dev/null
if [ -s "$marked" ]; then
    chmod 600 "$marked"
    chown claude:claude "$marked" 2>/dev/null || true
    mv "$marked" "$state"
else
    rm -f "$marked"
fi
