#!/bin/bash
# brain-mcp-scope — the MCP servers a run nobody is sitting at may load.
#
# Sourced, not run: it is a library, not a command. Left alone, the CLI
# loads every server it can find: the claude.ai connectors of the account
# brAIn is signed in with, and whatever the person added in the terminal.
# Those are the chat's and the terminal's. A background run is pre-approved
# for brAIn's own server and can use none of the others, so all they do
# there is fill its context, and be paid for, on every turn.
#
#   source /opt/scripts/brain-mcp-scope.sh
#   brain_mcp_scope $claude_cmd           # fills BRAIN_MCP_ARGS
#   $claude_cmd -p "${BRAIN_MCP_ARGS[@]}" …
#
# The shell's copy of what the panel passes (`engine.project_flags` and
# `--strict-mcp-config`): the project's file by name, when there is one,
# because naming a missing file is a refused run; and nothing else. A CLI
# that does not list the flag is not sent it, because an unknown flag ends
# the run unspoken.

BRAIN_MCP_ARGS=()

# brain_mcp_scope <claude command…>
# Fills BRAIN_MCP_ARGS. Only a yes is remembered, so a listener that started
# before the CLI could answer asks again for its next task. BRAIN_CLI_HELP
# keeps what the CLI said, for a caller with another flag to ask about.
BRAIN_CLI_HELP=""
brain_mcp_scope() {
    local config="${BRAIN_MCP_CONFIG:-/config/.mcp.json}"
    BRAIN_MCP_ARGS=()
    if [ "${_BRAIN_MCP_STRICT:-}" != yes ]; then
        BRAIN_CLI_HELP=$(timeout 20 "$@" --help < /dev/null 2>&1 || true)
        case "$BRAIN_CLI_HELP" in
            *--strict-mcp-config*) _BRAIN_MCP_STRICT=yes ;;
            *) return 0 ;;
        esac
    fi
    if [ -f "$config" ]; then
        BRAIN_MCP_ARGS+=(--mcp-config "$config")
    fi
    BRAIN_MCP_ARGS+=(--strict-mcp-config)
}
