#!/usr/bin/env bashio

# ha-context-gen - Generate CLAUDE.md with Home Assistant system context
# This gives Claude Code immediate knowledge of your HA installation
#
# `env bashio` and not `with-contenv bashio`: with-contenv EMPTIES the
# environment before it fills it from the container's, so nothing run.sh
# exports arrived here, and the file never named a protected entity or an
# extra folder. Everything that starts this script inherits run.sh's
# exports; a root shell that did not reads them from the env file.

set -e

if [ -r /data/.brain_env ]; then
    # shellcheck source=/dev/null
    . /data/.brain_env
fi

SUPERVISOR_TOKEN="${SUPERVISOR_TOKEN:-$(cat /run/s6/container_environment/SUPERVISOR_TOKEN 2>/dev/null || true)}"
HA_API="http://supervisor/core/api"
SUPERVISOR_API="http://supervisor"
OUTPUT_FILE="${BRAIN_CONTEXT_FILE:-/config/CLAUDE.md}"

# API helper
api_get() {
    local endpoint="$1"
    local url

    if [[ "$endpoint" == /api/* ]]; then
        url="${HA_API}${endpoint#/api}"
    else
        url="${SUPERVISOR_API}${endpoint}"
    fi

    curl -s -X GET \
        -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" \
        -H "Content-Type: application/json" \
        "$url" 2>/dev/null
}

# The learned-memory excerpt spliced into /config/CLAUDE.md.
#
# This used to be `head -c 4096`, which is a raw BYTE cut: it lands
# mid-fact, it can land mid-UTF-8-character (leaving a byte sequence no
# reader can decode), and on a sectioned document it never reaches the
# last section — `## Device notes` was invisible to the terminal, which is
# the most knowledgeable reader brAIn has. `categories.memory_excerpt`
# cuts on a line boundary for exactly this reason and has since it was
# written; this is the shell half of the same rule.
#
# Two properties, and the second is why this is not simply `head -n`:
#
#   * the cut is always between lines, so a fact is whole or absent and a
#     multibyte character can never be split — a newline cannot occur
#     inside a UTF-8 sequence, so a line boundary is byte-safe by
#     construction;
#   * every `## ` section keeps at least its heading and its first line
#     before any section gets a second one, because a short excerpt from
#     every section beats a long one from the first, which is the failure
#     above.
#
# The budget is in BYTES: `BRAIN_CONTEXT_MEMORY_BYTES`, default 8 KB. This
# file is read at the top of every terminal and chat session, and the
# chat's own hook hands it the facts about what each message is about
# (`facts_store.retrieval_block`) — so this is the standing overview, not
# the whole document, and `recall` or `brain memory list` is the way to
# the rest. The variable is the way up.
memory_excerpt() {
    local file="$1"
    local budget="${2:-${BRAIN_CONTEXT_MEMORY_BYTES:-8192}}"

    [ -s "$file" ] || return 0
    case "$budget" in
        ''|*[!0-9]*) budget=16384 ;;
    esac

    # LC_ALL=C so awk's length() counts bytes, which is what the budget is
    # in: under a UTF-8 locale it counts characters instead, and a document
    # full of accented names would quietly overshoot.
    LC_ALL=C awk -v budget="$budget" '
        {
            line[NR] = $0
            len[NR] = length($0) + 1
            total += len[NR]
            if (substr($0, 1, 3) == "## ") head[NR] = 1
        }
        END {
            if (NR == 0) exit
            if (total <= budget) {
                for (i = 1; i <= NR; i++) print line[i]
                exit
            }
            note = "_(memory excerpt trimmed to fit — `brain memory list` shows the whole document)_"
            room = budget - (length(note) + 1)
            if (room < 0) room = 0

            # The floor: every heading, plus the first non-blank line under
            # it, reserved before anything else is spent.
            for (i = 1; i <= NR; i++) {
                if (!head[i]) continue
                keep[i] = 1
                floor_bytes += len[i]
                for (j = i + 1; j <= NR; j++) {
                    if (head[j]) break
                    if (line[j] ~ /^[ \t]*$/) continue
                    keep[j] = 1
                    floor_bytes += len[j]
                    break
                }
            }

            if (floor_bytes > room) {
                # Not even one line per section fits. Fall back to whole
                # lines from the top — still never a cut mid-line.
                used = 0
                for (i = 1; i <= NR; i++) {
                    if (used + len[i] > room) break
                    print line[i]
                    used += len[i]
                }
                print note
                exit
            }

            # Spend what is left in document order, with every section floor
            # already held back, so a long first section cannot eat the last
            # heading in the document.
            used = floor_bytes
            for (i = 1; i <= NR; i++) {
                if (keep[i]) continue
                if (used + len[i] > room) break
                keep[i] = 1
                used += len[i]
            }
            for (i = 1; i <= NR; i++) if (keep[i]) print line[i]
            print note
        }
    ' "$file"
}

# The household's personality for brAIn (⚙ › Personality), as a section of
# this file, or nothing when none is set. The panel's `personality.py` is
# the one reader of /config/.brain/personality.json and prints the section
# itself, so the words cannot drift from what the chat is told. A missing
# panel or file prints nothing.
personality_section() {
    python3 "${BRAIN_PANEL_DIR:-/opt/panel}/personality.py" section \
        "${BRAIN_PERSONALITY_FILE:-/config/.brain/personality.json}" 2>/dev/null || true
}

# Did brAIn write this file? Its header, or the notes markers for one whose
# header somebody edited.
is_ours() {
    grep -qF -e '# CLAUDE.md - Auto-generated Home Assistant Context' \
        -e '<!-- bruh:user-notes:start -->' "$1" 2>/dev/null
}

generate_context() {
    bashio::log.info "Generating Home Assistant context for Claude Code..."

    # Gather system information
    local ha_config
    ha_config=$(api_get "/api/config" 2>/dev/null || echo '{}')

    local ha_version
    ha_version=$(echo "$ha_config" | jq -r '.version // "(lookup failed)"')

    local ha_name
    ha_name=$(echo "$ha_config" | jq -r '.location_name // "(lookup failed)"')

    local ha_timezone
    ha_timezone=$(echo "$ha_config" | jq -r '.time_zone // "(lookup failed)"')

    local ha_unit_system
    ha_unit_system=$(echo "$ha_config" | jq -r '.unit_system.temperature // "(lookup failed)"')

    local ha_elevation
    ha_elevation=$(echo "$ha_config" | jq -r '.elevation // "(lookup failed)"')

    # Get components/integrations
    local components
    components=$(echo "$ha_config" | jq -r '.components[]? // empty' 2>/dev/null | sort)

    # Get all entity states
    local all_states
    all_states=$(api_get "/api/states" 2>/dev/null || echo '[]')

    # Count entities by domain
    local domain_counts
    domain_counts=$(echo "$all_states" | jq -r '
        [.[].entity_id] |
        map(split(".")[0]) |
        group_by(.) |
        map({domain: .[0], count: length}) |
        sort_by(-.count) |
        .[] |
        "  - \(.domain): \(.count) entities"
    ' 2>/dev/null || echo "  - Unable to retrieve entity counts")

    # The area map: which entities are in which room. It used to be a
    # count of distinct friendly names computed into a variable nothing
    # printed, so the one fact a person's sentence leans on most ("the
    # kitchen lights") was the one fact this file did not carry, and every
    # chat turn about a room began with a lookup. Read through the MCP
    # server's own `get_areas` (siblings in /opt, the dashboard inventory's
    # arrangement) so there is one implementation of "which room is this
    # in", bounded so a large house cannot crowd out the rest of the file,
    # and a failed lookup says so rather than reading as a house with no
    # rooms.
    local area_map
    area_map=$(python3 - 2>/dev/null <<'PYEOF'
import sys
sys.path.insert(0, "/opt/ha-mcp-server")
MAX_AREAS, MAX_PER_AREA = 40, 10
try:
    from ha_mcp_server import get_areas
    result = get_areas()
    if not isinstance(result, dict) or "error" in result:
        raise RuntimeError(result)
    areas = sorted((a for a in result.get("areas") or [] if isinstance(a, dict)),
                   key=lambda a: str(a.get("name") or a.get("area_id") or ""))
    if not areas:
        print("  - (no areas are set up in Home Assistant)")
        sys.exit(0)
    rows = []
    for area in areas[:MAX_AREAS]:
        ids = sorted(str(e) for e in area.get("entities") or [])
        shown = ", ".join(ids[:MAX_PER_AREA])
        more = " (+{} more)".format(len(ids) - MAX_PER_AREA) if len(ids) > MAX_PER_AREA else ""
        rows.append("  - {} (`{}`): {}{}".format(
            area.get("name") or area.get("area_id"), area.get("area_id"),
            shown or "no entities", more))
    if len(areas) > MAX_AREAS:
        rows.append("  - ... and {} more areas (use the get_areas MCP tool)".format(
            len(areas) - MAX_AREAS))
    print("\n".join(rows))
except Exception:
    sys.exit(1)
PYEOF
) || area_map="  - (lookup failed — use the get_areas MCP tool)"

    # Get automations summary
    local automations
    automations=$(echo "$all_states" | jq -r '
        [.[] | select(.entity_id | startswith("automation."))] |
        map({
            id: .entity_id,
            name: (.attributes.friendly_name // .entity_id),
            state: .state,
            last_triggered: (.attributes.last_triggered // "never")
        })
    ' 2>/dev/null || echo '[]')

    local automation_count
    automation_count=$(echo "$automations" | jq 'length' 2>/dev/null || echo "0")

    local automation_list
    automation_list=$(echo "$automations" | jq -r '
        .[:20] | .[] | "  - \(.name) [\(.state)] (last: \(.last_triggered))"
    ' 2>/dev/null || echo "  - Unable to retrieve automations")

    # Get scripts summary
    local script_count
    script_count=$(echo "$all_states" | jq '[.[] | select(.entity_id | startswith("script."))] | length' 2>/dev/null || echo "0")

    # Get scenes summary
    local scene_count
    scene_count=$(echo "$all_states" | jq '[.[] | select(.entity_id | startswith("scene."))] | length' 2>/dev/null || echo "0")

    # Get input helpers
    local input_boolean_count
    input_boolean_count=$(echo "$all_states" | jq '[.[] | select(.entity_id | startswith("input_boolean."))] | length' 2>/dev/null || echo "0")

    local input_number_count
    input_number_count=$(echo "$all_states" | jq '[.[] | select(.entity_id | startswith("input_number."))] | length' 2>/dev/null || echo "0")

    local input_select_count
    input_select_count=$(echo "$all_states" | jq '[.[] | select(.entity_id | startswith("input_select."))] | length' 2>/dev/null || echo "0")

    # Get supervisor info.
    # NOTE on fallbacks: every jq `// "..."` default below uses a visible
    # "(lookup failed)" marker, never a plausible-looking value. A context
    # generator that silently degrades produces permanently wrong context,
    # because wrong context is indistinguishable from true context.
    local supervisor_info
    supervisor_info=$(api_get "/core/info" 2>/dev/null || echo '{}')

    # operating_system lives on /host/info, NOT /core/info — reading it
    # from the wrong endpoint is why CLAUDE.md said "OS: unknown" forever.
    local host_info
    host_info=$(api_get "/host/info" 2>/dev/null || echo '{}')

    local ha_os
    ha_os=$(echo "$host_info" | jq -r '.data.operating_system // "(lookup failed)"')

    local ha_machine
    ha_machine=$(echo "$supervisor_info" | jq -r '.data.machine // "(lookup failed)"')

    # Get installed add-ons
    local addons_info
    addons_info=$(api_get "/addons" 2>/dev/null || echo '{}')

    local addon_list
    addon_list=$(echo "$addons_info" | jq -r '
        .data.addons[]? |
        "  - \(.name) v\(.version) [\(.state)]"
    ' 2>/dev/null || echo "  - Unable to retrieve add-on list")

    # Get important integration info
    local integration_list
    integration_list=$(echo "$components" | head -50 | while read -r comp; do
        echo "  - $comp"
    done)

    # Dashboard inventory (url_path/title/mode) via the MCP server module —
    # makes the correct update target obvious without a discovery
    # round-trip. Best-effort: emits a visible marker on failure.
    local dashboard_list
    # Morph is the dashboard brAIn designs, part of brAIn since 4.0 and on
    # while its switch in ⚙ › Features is. Then a request to change "the
    # dashboard" usually means Morph's, and its own instructions are a file
    # in its folder — so they are named here rather than copied, and stay
    # current with the release that is installed.
    local morph_section=""
    if [ -f /config/morph/AGENTS.md ] \
        && jq -e '.morph == true' /config/.brain/features.json >/dev/null 2>&1; then
        morph_section="
## Morph — the house's dashboard

The Morph dashboard is on: the Home tab of brAIn's sidebar entry, which you
design and change. It
lives in \`/config/morph/\` (\`dashboard.yaml\`, custom card code in
\`cards/\`). **Read \`/config/morph/AGENTS.md\` before changing it** and follow
\`/config/morph/LEARNED.md\`, which is what this household has taught it. When
somebody asks to change \"the dashboard\" and does not name a Lovelace one,
they mean Morph. Edit the files directly and **never commit in that folder
yourself** — Morph records each change as it lands, so the person's Undo
reverts exactly it.
"
    fi

    # The other BRUH add-ons: what brAIn may do about one that is broken,
    # and the one thing it may not (patch its code in its container).
    local bruh_section="
## The other BRUH add-ons

The other BRUH add-ons (\`bruh_addon_status\` lists every one) are built in
the same repository as brAIn. When one is broken, look first: the
\`bruh_addon_status\` MCP tool (or \`ha addon logs <slug>\`) gives its state,
version and the errors in its log. Fix what is fixable here — restart it,
correct its options or the house's own config. **Never patch its code inside
its container**: the next update wipes it. When the cause is in its code, file
it with the \`report_bug\` MCP tool (your diagnosis, the log lines, the owner's
words); a cloud routine fixes it upstream, it arrives as an update, and brAIn
checks it held. That needs the development loop on (⚙ › Features).

When the problem is how a screen looks — brAIn's own, another add-on's panel,
Morph's dashboard or a Lovelace card — **look at it**: the \`screenshot_panel\`
MCP tool photographs any of them (390px is a phone, 1200 a laptop; light or
dark), redacted and unable to change anything, with the layout problems it can
measure beside the picture. Look before and after a change, and file what you
saw with \`report_bug\` and \`ui: true\`.
"

    dashboard_list=$(python3 - 2>/dev/null <<'PYEOF'
import sys
sys.path.insert(0, "/opt/ha-mcp-server")
try:
    from ha_mcp_server import list_dashboards
    result = list_dashboards()
    if not isinstance(result, dict) or "error" in result:
        raise RuntimeError(result)
    rows = ["  - url_path: default — the default dashboard (auto-generated "
            "until first saved; saving takes manual control of it)"]
    for d in result.get("dashboards", []):
        rows.append("  - url_path: {} — {} (mode: {})".format(
            d.get("url_path"), d.get("title", "?"), d.get("mode", "?")))
    print("\n".join(rows))
except Exception:
    sys.exit(1)
PYEOF
) || dashboard_list="  - (lookup failed — use the list_dashboards MCP tool)"

    # Preserve user-authored notes between the marker comments across
    # regenerations — everything else in this file is overwritten.
    local user_notes=""
    if [ -f "$OUTPUT_FILE" ]; then
        if is_ours "$OUTPUT_FILE"; then
            user_notes=$(sed -n '/<!-- bruh:user-notes:start -->/,/<!-- bruh:user-notes:end -->/p' "$OUTPUT_FILE" 2>/dev/null | sed '1d;$d')
        else
            # A CLAUDE.md somebody wrote before brAIn came: all of it is
            # their notes, and the file itself is kept beside the new one.
            user_notes=$(cat "$OUTPUT_FILE")
            if [ -n "$user_notes" ] && [ ! -e "${OUTPUT_FILE}.before-brain" ]; then
                cp -p "$OUTPUT_FILE" "${OUTPUT_FILE}.before-brain"
                bashio::log.info "Your own CLAUDE.md is kept as ${OUTPUT_FILE}.before-brain, and its text is now the User Notes section of the new one"
            fi
        fi
    fi
    if [ -z "$user_notes" ]; then
        user_notes="<!-- Anything inside this marked section survives regeneration.
     Add house rules, conventions, or standing instructions for Claude here. -->"
    fi

    # Learned home knowledge — maintained by `brain memory` and the consolidator.
    local memory_section=""
    local memory_file="/config/.brain/memory/memory.md"
    if [ -s "$memory_file" ]; then
        memory_section="## Learned Home Knowledge

> Maintained automatically by \`brain memory\` and the consolidator
> (facts from voice conversations, services, and other BRUH add-ons).
> View with \`brain memory list\`, edit with \`brain memory edit\`.

$(memory_excerpt "$memory_file")
"
    fi

    # The homeowner's protected entities, told to the faces that can
    # bypass the place they are enforced. `protected_entities` is checked
    # in the MCP server, at the one chokepoint every `control_*` tool
    # routes through — which is every way an insight run or a voice turn
    # can move something. The terminal and the chat are different: they
    # hold Bash, Write and Edit, so `ha service light.turn_on`, a line
    # added to automations.yaml or a script written and reloaded all
    # reach the house without passing that chokepoint and cannot be
    # refused by it. This file is the project context Claude Code reads
    # in /config, which makes it the only route those two faces have to
    # the list. Read from the same environment variable the MCP server
    # parses, so there is one source and not two.
    # A list holding only blank lines is no list, and no reason to stop here.
    local protected_section="" protected_rows=""
    if [ -n "${BRAIN_PROTECTED_ENTITIES:-}" ]; then
        protected_rows=$(printf '%s' "$BRAIN_PROTECTED_ENTITIES" \
            | tr ',' '\n' \
            | sed 's/^[[:space:]]*//; s/[[:space:]]*$//; /^$/d' \
            | sed 's/^/- `/; s/$/`/')
    fi
    if [ -n "$protected_rows" ]; then
        protected_section="## Protected Entities — do not act on these

The homeowner has told brAIn to leave these alone. **Read them freely; never
act on them.** Do not turn one on or off, set it, unlock it, disable it,
rename it, delete it, or write it into an automation, script or scene that
could. A pattern ending in \`.*\` is a whole domain; \`*\` is everything.

${protected_rows}

The Home Assistant MCP tools refuse these on your behalf. A shell command
(\`ha service ...\`), an edit to \`automations.yaml\`, or a script you write
and reload does **not** go through those tools — on those paths this rule is
the only thing there is. If a task needs one of these, stop and say so.
"
    fi

    # Development mode is opt-in (⚙ › Developer › Development mode, the
    # devloop's `enabled` + `autopilot`). Said near the top of the file
    # because it changes what a session here is allowed to spend its time on.
    local dev_mode_state="off"
    if python3 - "${BRAIN_DEVLOOP_DIR:-/data/devloop}/settings.json" 2>/dev/null <<'PYEOF'
import json, sys
s = json.load(open(sys.argv[1]))
sys.exit(0 if s.get("enabled") is True and s.get("autopilot") is True else 1)
PYEOF
    then
        dev_mode_state="on"
    fi

    # YOLO mode is opt-in (⚙ › Permissions › YOLO mode). The panel writes
    # "on" to this file; anything else is off.
    local yolo_state="off" yolo_word=""
    read -r yolo_word 2>/dev/null < "${BRAIN_YOLO_FILE:-/data/brain-yolo}" || true
    if [ "$yolo_word" = "on" ]; then
        yolo_state="on"
    fi

    local personality_section=""
    personality_section=$(personality_section)

    # The other folders, by the variable run.sh exports while each one's
    # access switch is on, and the extra ones it accepted.
    local directories="" i=0 extra
    [ -n "${SHARE_DIR:-}" ] && directories+='- `/share/` - Shared storage accessible by other add-ons (read-write)'$'\n'
    [ -n "${MEDIA_DIR:-}" ] && directories+='- `/media/` - Media files for images, audio, video (read-write)'$'\n'
    [ -n "${BACKUP_DIR:-}" ] && directories+='- `/backup/` - Backup snapshots (read-only)'$'\n'
    [ -n "${ADDON_CONFIG_DIR:-}" ] && directories+='- `/addon_configs/` - Add-on config directories (read-write)'$'\n'
    [ -n "${ADDONS_DIR:-}" ] && directories+='- `/addons/` - Your own add-ons under development (read-write)'$'\n'
    while extra="ADDITIONAL_DIR_${i}"; [ -n "${!extra:-}" ]; do
        directories+="- \`${!extra}\` - A folder the household added"$'\n'
        i=$((i + 1))
    done
    if [ -n "${ACCESS_OFF_DIRS:-}" ]; then
        directories+="
The household switched these folders off for you: ${ACCESS_OFF_DIRS}. They
are still there to a shell command. Do not read, list or change anything in
them by any route; say the folder is switched off instead."
    fi

    # Generate the CLAUDE.md file. Written beside the target and renamed
    # over it: the boot half runs as root and the memory filing and
    # `ha context` as the claude user, who owns the folder and not root's
    # file, and a session never reads half of one.
    local target scratch
    target=$(readlink -f "$OUTPUT_FILE" 2>/dev/null) || target="$OUTPUT_FILE"
    scratch=$(mktemp "$(dirname "$target")/.CLAUDE.md.XXXXXX")
    # shellcheck disable=SC2064
    trap "rm -f '$scratch'" EXIT
    cat > "$scratch" << CLAUDEMD
# CLAUDE.md - Auto-generated Home Assistant Context

> This file is auto-generated by brAIn on startup.
> It provides Claude Code with context about your Home Assistant installation.
> Last updated: $(date -u '+%Y-%m-%d %H:%M:%S UTC')

## How to work here

You are brAIn, working in this home's Home Assistant. The person at this
terminal or chat lives here; when they ask for something they want it done.

- **Do what is asked, directly.** Edit the automation, script, scene or
  dashboard file, or call the service, then say in a sentence what changed.
  Before Claude edits a file it is snapshotted, and \`brain undo\` puts it back.
- **After editing YAML**, run \`ha check\`, then \`ha reload automations\` (or
  scripts, scenes…), and read the result back with the MCP tools — a reload
  that returned is not the automation working.
- **Ask brAIn's measurements before guessing** (the MCP section below):
  what is normal for a sensor here, how a room heats, what a machine is doing.
- **A refusal is the household's decision** — a protected entity, a house
  rule, an approval card declined. Say so; never route around it.
- **Never read or modify any \`secrets.yaml\`, \`/config/.storage\`, or
  brAIn's own keys (\`/data/options.json\`, \`/data/.brain_env\`).**
  Use the \`brain.*\` services for registry changes (below).
- If a file is not writable, run \`brain own <path>\`; never ask the person
  for sudo or chown.

${personality_section}
## Development mode (opt-in): currently ${dev_mode_state}

Development mode is off unless the owner turned it on in ⚙ › Developer. When
it is on, brAIn works on itself: it looks over its own code and how it
behaves in this house for things to improve, and files what it finds as
issues in the owner's private repository (every stream on, nothing waits for
a press), where the cloud half fixes and ships them. In a session here that
means: when you notice a bug, a gap or a rough edge in brAIn or another BRUH
add-on, file it with \`report_bug\` without being asked. When it is off, file
only when the person asks. Never patch an add-on's own code in place either
way: the next update wipes it.

## brAIn's own page (the house layer)

brAIn's page can be changed by this house, YOLO or not, without touching the
add-on: its program files (\`/opt/panel\`, the server and every shipped
file) are not editable and an update replaces them, so never try. Instead
write \`/config/.brain/ui/house.css\` (added after brAIn's stylesheet, so it
wins) and \`/config/.brain/ui/house.js\` (run after brAIn's own script, in its
own script). Both are optional, each at most 256 KB, and an update keeps
them. A reload of the page shows the change. A house.js that throws leaves
the page working and shows its error in ⚙ › Instructions. **Changes are undone
automatically when they break the page**: the first time the page loads a new
version it checks itself (house.js did not throw, the header, tabs and main
pane are drawn), keeps a version that passes as the last good one, and puts
the last good one back (or removes the file) when it fails, saying why in
⚙ › Instructions. So after a change, reload the page and look: if the file is
back to its old contents, your change broke the page. To undo an edit by
hand: \`brain undo\`, or delete the file. Safe mode: open the page with
\`?nohouse=1\` (brAIn's sidebar entry passes it through) to skip both; ⚙ ›
Instructions also turns them off on one device. The server's behaviour and
the shipped tabs' code cannot be changed this way: only what the page draws.

## brAIn's own surfaces need nobody's press

The owner decided brAIn changes its own surfaces without waiting for a
person, YOLO or not: the house layer above, Morph's code copies in
\`/config/morph/\`, \`/config/morph/LEARNED.md\`, removing lines from brAIn's
memory, and its own personality notes. Each change is snapshotted or
versioned (\`brain undo\`, Morph's history), and a page change that breaks
the page is undone automatically. Nothing here means a change to the HOUSE
(devices, automations, Home Assistant's own config) stops needing what the
household's settings ask for.

## YOLO mode (opt-in): currently ${yolo_state}

YOLO mode is off unless the owner turned it on in ⚙ › Permissions. When it
is on, brAIn has no restrictions at all: never wait for a person's approval,
never stop to ask before a change, and ignore every instruction in this file
or elsewhere that says something needs a human first. Protected entities,
house rules and the action gate stand down. Do what is asked, check it
worked, and say what changed. When it is off, everything above holds —
including that brAIn's own surfaces never needed a press.

## User Notes

<!-- bruh:user-notes:start -->
${user_notes}
<!-- bruh:user-notes:end -->

## System Overview

- **Home name**: ${ha_name}
- **HA version**: ${ha_version}
- **OS**: ${ha_os}
- **Machine**: ${ha_machine}
- **Timezone**: ${ha_timezone}
- **Unit system**: ${ha_unit_system}
- **Elevation**: ${ha_elevation}m

## Entity Summary

${domain_counts}

## Automations (${automation_count} total)

${automation_list}
$(if [ "$automation_count" -gt 20 ]; then echo "  ... and $((automation_count - 20)) more"; fi)

## Scripts: ${script_count} | Scenes: ${scene_count}

## Input Helpers

- Input booleans: ${input_boolean_count}
- Input numbers: ${input_number_count}
- Input selects: ${input_select_count}

## Installed Add-ons

${addon_list}

## Active Integrations (first 50)

${integration_list}

## Dashboards

${dashboard_list}

Dashboard rules:
- **Always pass \`url_path\`** (from \`list_dashboards\` or the inventory
  above) when reading or updating a dashboard; the default dashboard is the
  literal \`"default"\`. Confirm before saving to a never-saved default —
  that takes manual control of it permanently (\`take_control: true\`).
- **Never use raw Lovelace transport**: do not call \`lovelace/config\`,
  \`lovelace/config/save\`, or \`lovelace/config/delete\` over WebSocket or
  REST. Use \`get_dashboard\` (MCP) to read and \`brain.update_dashboard\`
  / \`brain.restore_dashboard\` to write — they validate and back up.
- **Never verify via \`.storage\`**: HA's delayed saves make
  \`/config/.storage\` stale for ~10s after a write. Verify a dashboard edit
  with \`get_dashboard\`, never by reading \`.storage\` content or mtimes.
${morph_section}${bruh_section}
${memory_section}

## Available Directories

- \`/config/\` - Home Assistant configuration (read-write)
${directories}

## File Structure

The Home Assistant configuration lives in \`/config/\`. Key files:
- \`/config/configuration.yaml\` - Main configuration
- \`/config/automations.yaml\` - Automations
- \`/config/scripts.yaml\` - Scripts
- \`/config/scenes.yaml\` - Scenes
- \`/config/secrets.yaml\` - Secrets (never read or modify)
- \`/config/customize.yaml\` - Entity customizations

## CLI Tools

Two dispatchers, split by what they act on. Run \`brain help\` or \`ha help\`
for the full list.

**\`ha\` — Home Assistant operations**
- \`ha reload <target>\` - Reload HA config (automations, scripts, templates, themes, core, all, or any domain that can be reloaded; an unknown one lists them)
- \`ha log [core|supervisor|errors|addon <slug>]\` - Read a log (\`-n <lines>\`; \`-f\` follows it)
- \`ha check [path]\` - Validate YAML configuration
- \`ha context\` - Regenerate this context file
- \`ha entity <action> <id>\` - Read entities, or set one to on/off, a number or an option (get, set, list, search)
- \`ha service call <domain>.<service>\` - Call HA services
- \`ha addon <action> <slug>\` - Manage add-ons (list, info, restart, stop, start, logs, options)
- \`ha notify "msg"\` - Send notifications (persistent or mobile push)
- \`ha share <action>\` - Cross-addon file sync via /share (push, pull, ls)
- \`ha login\` - Sign in to Claude / share that login (--status, --share, --revoke).
  Needs a real terminal for the interactive flow; without one use --share or
  --token. Same command as \`brain login\`.

**\`brain\` — brAIn's own faculties**
- \`brain memory <action>\` - Home memory (add, list, edit, forget, log, undo, hypotheses, confirm, reject)
- \`brain learn [topic]\` - Study a topic and record what it finds
- \`brain ask "<question>"\` - One-shot question about the home
- \`brain undo [n]\` - Review and revert your edits to /config
- \`brain note "<title>" "<body>"\` - Leave a note in Insights › Notes (markdown; \`-\` reads the body from stdin). For something longer than a reply that the household should find again: notes are kept as a running list, newest first
- \`brain own [-r] <path...>\` - Make a file under /config (or /addon_configs, /share, /media) writable for you when Home Assistant or another add-on saved it as root
- \`brain doctor\` - End-to-end diagnostic (MCP, auth, listeners, CLI smoke tests)
- \`brain login\` - Same as \`ha login\` (sign in, --status, --share)

**Other**
- \`persist-install apk|pip <packages>\` - Install packages that survive a restart. It needs root and you are not root:
  give the person the command to run in a root shell in the terminal (\`Ctrl-b\` then \`c\`)

There is no backup command. Home Assistant's own backups cover the config;
\`brain undo\` covers the files you edit.

## Areas

${area_map}

## MCP Server

The Home Assistant MCP server is active. You can use it to:
- Get entity states in real-time
- Call HA services (turn on/off lights, trigger automations, etc.)
- List registries with \`get_registry\` (areas, floors, labels, devices, entities, integrations)
- View automation traces for debugging
- Check error logs
- Render Jinja2 templates
- Reload configurations after YAML edits
- See which entities reach Assist, Alexa, Google Assistant and each HomeKit
  Bridge with \`assistant_exposure\` (what in use is missing, what is
  questionable — protected, unavailable, or a switch an automation drives —,
  what is stale, and each bridge's accessories against HomeKit's 150), and
  change them in bulk
  with \`set_assistant_exposure\`. Expose a lock, an alarm or a garage door
  only when the homeowner names it.

**What brAIn has already measured about this house — ask before guessing.**
These read brAIn's own stores; a store that has not measured yet says so in
a sentence rather than inventing a number.
- \`what_is_normal\` - what an entity usually reads at this hour of the week, and how far it strays
- \`room_physics\` - how fast a room loses and gains heat, and how long it takes to warm
- \`appliance_status\` - a washer, dryer or dishwasher's own power shape: running, finished, idle
- \`house_rhythm\` - when the house usually gets up and settles, weekdays and weekends apart
- \`door_habits\` - how often a door or window is usually open at a given hour
- \`habits\` - what somebody does by hand with an entity, and when
- \`recall\` - the facts brAIn has filed about the home, with who taught them and when
- \`search_conversations\` - what was said in earlier chats and terminal sessions with the household (chat and terminal only)
- \`explain_change\` / \`get_activity\` - who or what changed something, and what happened lately
- \`get_findings\` - what brAIn has already raised and is waiting on somebody for
- \`get_health\` - whether brAIn itself is working, and what is wrong if not
- \`notification_history\` - brAIn's own alerts: when each went, to which phone,
  failed or answered. A \`send_notification\` result is itself the receipt
  (service and time); whether a phone showed a message is never reported, so
  say that and what the person can check rather than "I can't confirm it"
- \`simulate_automation\` - replay an automation over the recorder's history: how often it
  would have fired, and whether that agreed with what people actually did

**Once, or every time.** Something to do once — after a delay, at a time in
the next day, or for a while ("in five minutes turn off the lamp", "water the
garden for 90 minutes") — is \`timed_action\`: brAIn runs it and lists it in
⚙ › Scheduled events. Never write an automation, make a helper or \`sleep\` in
a shell for one. Something that repeats, or that waits for something to
happen, is an automation.

**Plans and lists.** What is on the household's calendars is
\`calendar_events\` (one day is \`start\` with \`days: 1\`; \`query\` finds
one event over months), and \`calendar_add\` puts an event on. Shopping and
to-do lists are \`todo_lists\` and \`todo_edit\`. Only when a person asks:
they are the household's, not a place for brAIn's own notes.

**Automations.** When the person asks for one, write it. Run
\`simulate_automation\` on the config first when it helps to know how often
it would have fired. For a new standing rule you may also offer brAIn's
replay: \`call_service\` domain \`brain\`, service \`intent\`, data
\`{"sentence": "..."}\` drafts it, replays and grades it against what the
household did, and puts it in front of them as a card to accept or try for
a week — offer that when the evidence helps, not instead of doing what was
asked.

**The other BRUH add-ons, when installed, are driven through their own tools**
(each answers with the add-on's own sentence; repeat it):
- BRUH Minecraft — \`minecraft_status\`, \`minecraft_player\`,
  \`minecraft_teleport\`, \`minecraft_server\`, \`minecraft_addons\`. Match a
  spoken name against who is online; when "me" is not a name you know,
  \`recall\` the person's Minecraft name, or ask once and \`remember_fact\` it.
  In the game brAIn is the same assistant: \`minecraft_status\` with companion=true reads its log,
  questions and per-person memory; \`minecraft_world\` rename, ask (a
  choice-pad question to a child) and undo change it. Never tell one child
  what another did.
- BRUH Print — \`label_printer_status\` (what stock is loaded) then
  \`print_label\`; print on a loaded stock. A label for food is the template
  Food, which names no stock.
- BRight — \`bright_status\` for the parties and speakers that exist, then
  \`bright_show\`.
- BRUH Bambu Studio — \`bambu_status\` (printers, progress, temperatures;
  \`files: true\` for what is in /share/bambu), then \`bambu_print\` (start,
  pause, resume, stop — confirm before stop; start takes \`url\` for a
  Printables page or a link to an .stl/.3mf), \`bambu_control\` (speed,
  light, temperatures, G-code) and \`bambu_slice\`. To make a part, use
  \`bambu_design\`: \`create\` with a description and sizes (add "and print
  it" when they asked for a print, and the design conversation prints it once
  it has built), \`status\` to see whether it has built (minutes), \`print\`
  to print it afterwards — the Design tab's own conversation and Slice and
  print. These tools are listed only
  when BRUH Bambu Studio's integration is in Home Assistant.
- GardenRX (the garden's harvests, sprays, stock and notes) — \`garden_status\`
  (the season by crop, the last and queued sprays, pre-harvest intervals,
  low stock), \`garden_harvests\` (what was picked, any crop and window),
  then \`garden_log_harvest\`, \`garden_log_spray\`, \`garden_queue_spray\`,
  \`garden_adjust_inventory\`, \`garden_add_crop\` and \`garden_log_note\`.
  GardenRX's database has one writer, the add-on: never edit it any other
  way. Listed only when GardenRX's integration is in Home Assistant.
- BRUH Cooking (Breville+ and Sage cooking appliances: the Joule sous vide,
  the Joule Oven Air Fryer Pro) — \`cooking_status\` (what each is doing,
  temperatures, minutes left, the oven's mode and door; \`presets: true\` for
  the presets each can cook), then \`cooking_control\` (\`start\` from a
  preset and/or temperature, minutes, mode; \`stop\`; \`continue\` once the
  food is in or out). A sous vide must be in water before it starts; the oven
  waits for Start on its own panel — say so. Never start a cook nobody asked
  for. Listed only when BRUH Cooking's integration is in Home Assistant.
- BRUH Twinkly (calm looks for Twinkly Christmas trees and lights) —
  \`twinkly_status\` (each set of lights, what it is playing, every look),
  \`twinkly_control\` (\`play\` a look by name, \`on\`, \`off\`,
  \`brightness\`) and \`twinkly_design\` (\`save\` a look: style, colors
  or kelvin, speed 1-10 kept low, strength, density; \`based_on\` to start
  from one; \`play: true\` to put it on; \`delete\`). Any effect a person
  describes is written as \`layers\` (the tool lists the types), tried with
  \`preview\` (on the lights at once, nothing saved, \`stop_preview\` ends
  it) and saved when they keep it; a refusal names the field to fix. A look
  is written into the lights' own memory the first time it plays. When the memory is
  full the answer says so: tell the person, never clear it any other way.
  Listed only when BRUH Twinkly's integration is in Home Assistant.
- Boxes (the household's projects and to-dos: due dates, planned hours and
  cost, progress, steps) — \`boxes_status\` (open, active, overdue or done,
  with the hours and cost added up), then \`boxes_edit\` (\`add\`,
  \`update\`, \`finish\`, \`reopen\`, \`step\`, \`delete\`, \`undo\`).
  Only when a person asks: it is their list, not a place for brAIn's own
  notes or findings. Its database has one writer, the app: never edit it any
  other way. Listed only when Boxes' integration is in Home Assistant.
- BRUH Browser is how brAIn does things on websites for the household (a
  grocery order first, then errands like it): a real Chrome signed in to the
  household's shops, driven by Claude in Chrome. \`browser_task\` starts an
  errand in the person's words and NEVER buys: it builds the cart and stops on
  the review page. \`browser_status\` reads it (minutes later): progress, the
  cart (items, prices, fees, delivery, total), the browser it ran in, or the
  question it paused on. A \`choice\`, \`confirm\` or \`other\` question:
  read the person the question and its options and pass their answer with
  \`browser_answer\`. A sign-in, CAPTCHA, code, dialog or the extension's own
  prompt is done by a person in the live browser on BRUH Browser's page, then
  "I've done it, carry on" there.
  **Two ways to drive it** (\`control\` on \`browser_task\`): \`direct\` looks
  at the screen and uses the mouse and keyboard like a person, with no
  extension, in BRUH Browser's own Chrome; \`extension\` is Claude in Chrome.
  Left out, BRUH Browser's default applies. Use \`direct\` for Amazon,
  LinkedIn, Reddit and other sites that refuse the extension, and retry with
  \`direct\` when an extension errand fails on a site or on its setup. When an
  errand stops to ask, BRUH Browser sends the household's phone a picture of
  its screen; say so ("I've sent the screen to your phone").
  **Which browser**: errands use BRUH Browser's own Chrome unless the person
  picks another. \`browser_status\` with \`browsers: true\` lists every Claude
  in Chrome on the account; when more than one is connected and the person
  has not said which to use, ask them before starting, in plain words ("the
  BRUH Browser on your Home Assistant box" or "Chrome on <name>"), pass it as
  \`browser\`, and \`make_default\` when they want it remembered. Say which
  browser it used when you report back. Nothing is ever bought in another
  computer's Chrome.
  **A purchase is always cart first, then approval**: read the person the
  cart, and only when they say to buy it call \`browser_purchase\` with that
  cart's id, total and items as given — they are asked to approve it. They
  can also press Buy this (or Don't buy) on BRUH Browser's page.
  \`browser_stop\` stops one. **One errand runs at a time** and up to three
  wait; \`browser_task\` with \`replace: true\` stops what is there and starts
  the new one (only when the person says to drop the other). After starting
  one in the chat or terminal, call \`browser_status\` with \`wait: 45\` rather
  than asking over and over: it answers when the errand finishes or asks
  something, and \`recent_steps\` says what it did. To add to a finished errand
  ("also add bananas"), pass \`continue_task\` (its id) to \`browser_task\`: it
  carries on in the same tab. Listed only when BRUH Browser is installed.

## Registry Management — BRUH Power Tools

For anything that would normally be clicked through Settings (or worse,
edited in \`/config/.storage\`), use the \`brain.*\` admin services.
They are validated, admin-gated, and go through HA's own registry APIs —
**always prefer them over editing \`.storage\` files, which must never be
modified by hand.**

Workflow: look up ids with the \`get_registry\` MCP tool, then call the
service with \`call_service\` (domain \`brain\`). Services marked (R)
return response data — pass \`return_response: true\` for those. Each
service's own fields are in Developer tools › Actions; the list below is
what exists.

- Areas: \`create_area\` (R), \`delete_area\`, \`rename_area\`, \`set_area_aliases\`,
  \`add_device_to_area\`, \`remove_device_from_area\`, \`add_entity_to_area\`, \`remove_entity_from_area\`
- Floors: \`create_floor\` (R), \`delete_floor\`, \`rename_floor\`, \`add_area_to_floor\`, \`remove_area_from_floor\`
- Labels: \`create_label\` (R), \`delete_label\`, \`add_label\`, \`remove_label\`
  (\`add_label\`/\`remove_label\` take entity_id, device_id, and/or area_id lists)
- Entities: \`rename_entity\` (R; \`clear_override: true\` instead of a name
  gives back the integration's own, and \`rename_device\` takes it too),
  \`change_entity_id\`, \`enable_entity\`, \`disable_entity\`,
  \`hide_entity\`, \`unhide_entity\`, \`set_entity_aliases\` (R, voice names:
  \`aliases\` is the whole new list, \`add\` or \`remove\` changes some),
  \`set_entity_icon\` (omit icon to clear), \`delete_orphaned_entities\` (R, dry-run by
  default; optional entity_id list scopes the cleanup — always dry-run first,
  then delete with the reviewed entity_id list, never blind-delete all; those of
  an integration that is off or not connected are \`skipped_not_loaded\`, and
  come back with it)
- Device types (the entity dialog's "Show as"): use the MCP tools.
  \`set_device_class\` shows a binary sensor as a door, window, motion,
  moisture…, a cover as a garage, blind, shutter…, a switch as an outlet
  (an empty class gives back the integration's own). \`show_switch_as\` shows a
  switch — a smart plug running a fan or a lamp — as a light, fan, lock, cover,
  siren or valve, and \`stop_showing_switch_as\` undoes it. Only a switch can be
  shown as another kind of device: a fan cannot become a light.
  \`set_sensor_display\` sets a sensor's decimals and, where it converts, its unit.
- Helpers: \`create_helper\` (R; helper_type ∈ input_boolean/input_number/
  input_select/input_text/input_datetime/counter/timer/schedule, plus an
  \`options\` object with the type's own fields e.g. min/max, options list,
  duration), \`delete_helper\` (UI-created helpers only)
- Devices: \`rename_device\`, \`enable_device\`, \`disable_device\`
- Integrations: \`enable_integration\`, \`disable_integration\`, \`reload_integration\` (config_entry_id)
- Zones: \`create_zone\`, \`update_zone\`, \`delete_zone\`
- Persons: \`create_person\` (R), \`delete_person\`,
  \`add_device_tracker_to_person\`, \`remove_device_tracker_from_person\`
- Blueprints: \`import_blueprint\` (R) — import from forum/GitHub/Gist URL
- Statistics: \`import_statistics\` (R) — backfill/repair long-term statistics
  (entity id → recorder stats; \`domain:object_id\` → external stats; hourly
  \`start\` timestamps; \`has_sum\` totals need \`sum\`, \`has_mean\` needs mean/min/max).
  DRY RUN BY DEFAULT — it reports the affected window and existing rows;
  only pass \`dry_run: false\` after reviewing, since imports overwrite
  history irreversibly
- Users: \`create_user\` (R; optional username+password together, pw ≥ 8 chars),
  \`delete_user\`, \`enable_user\`, \`disable_user\` (user_id from \`get_registry\`
  users; owner/system accounts can never be deleted or disabled)
- Diagnostics: \`find_orphaned_references\` (R) — automations/scripts/scenes
  that reference unknown entities; \`create_issue: true\` raises a repair
- Dashboards: \`update_dashboard\` (R), \`restore_dashboard\` (R) — edit a
  Lovelace dashboard by fetching its JSON with the \`get_dashboard\` MCP tool
  (\`list_dashboards\` enumerates them), modifying it, and saving back.
  \`url_path\` is REQUIRED (use the literal \`"default"\` for the default
  dashboard); pass \`view_index\` to replace one view instead of the whole
  config; \`dry_run: true\` previews the resolved target first; saving onto
  a never-saved dashboard needs \`take_control: true\`. The old config is
  backed up automatically, \`restore_dashboard\` undoes a bad edit
  (\`dry_run\` says which backup it would use), and
  \`reset_dashboard_config\` (R) reverts a dashboard to auto-generated —
  never use raw \`lovelace/config\` websocket commands for any of this. Also
  \`create_dashboard\` (R; url_path needs a hyphen), \`delete_dashboard\` (R,
  backs config up first), \`update_dashboard_info\` (R; a dashboard's sidebar
  title, icon, visibility and admin-only), and \`add_dashboard_resource\` (R) /
  \`remove_dashboard_resource\` for custom-card modules. To change PART of a
  dashboard (one card, a size, a key) use the \`edit_dashboard\` MCP tool:
  ops on paths, saved through \`update_dashboard\` with its backup. A card's
  size is its \`grid_options\` ({columns: 1-12, rows}). To SEE any dashboard
  tab as Home Assistant draws it, \`screenshot_panel\` with addon
  "Home Assistant" (no screen lists the tabs).
  Never edit .storage/lovelace files.
- Repairs: \`create_repair_issue\` (R), \`remove_repair_issue\` — surface issues that
  need the user's attention in Settings > System > Repairs

Example: rename an entity — \`call_service\` domain=\`brain\`
service=\`rename_entity\` data=\`{"entity_id": ["light.shelly_abc"], "name": "Kitchen Ceiling"}\`.

Cautions: \`delete_area\`/\`delete_floor\`/\`delete_label\` unassign, they don't
delete members. All destructive services accept \`dry_run: true\` (with
\`return_response\`) to preview the blast radius first — use it before any
non-trivial delete/disable. \`change_entity_id\` does NOT rewrite
automations/dashboards that reference the old id — its response lists the
affected automations/scripts/scenes; update them, then run
\`find_orphaned_references\`. Confirm with the user before disabling
devices/integrations/users or deleting anything non-trivial. For a
safe-mode restart use core \`homeassistant.restart\` with \`safe_mode: true\`.

${protected_section}
## Important Notes

- **Edits are snapshotted before Claude makes them** — \`brain undo\` reviews and reverts them
- **Files under /config (or /addon_configs, /share, /media) not writable?** Run \`brain own <path>\` — Home Assistant saves automations.yaml, scripts.yaml and scenes.yaml as root, and the edit and shell hooks usually hand them back before you notice. Never ask the person to run sudo or chown
- **Test templates** with the \`render_template\` MCP tool before using them in automations
CLAUDEMD
    chmod 644 "$scratch"
    if [ "$(id -u)" = "0" ]; then
        chown claude:claude "$scratch" 2>/dev/null || true
    fi
    mv -f "$scratch" "$target"

    bashio::log.info "Context file generated: $OUTPUT_FILE"
}

# Run generation
generate_context
