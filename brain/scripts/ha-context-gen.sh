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
# What is kept, in the order it is kept, is why this is not simply `head -n`:
#
#   * the cut is always between lines, so a fact is whole or absent and a
#     multibyte character can never be split — a newline cannot occur
#     inside a UTF-8 sequence, so a line boundary is byte-safe by
#     construction;
#   * EVERY line that says not to raise, report or suggest something is
#     kept, wherever it stands and whatever the budget, with the lines that
#     belong to it (an indented line, a list it introduces, the section it
#     is the heading of): one left out is a run that brings up what the
#     household has settled. The document is prose, so its words are all
#     there is to go by. The test is a wide one on purpose: a line kept for
#     nothing costs its own length;
#   * every `## ` section keeps its heading and its first line, because a
#     short excerpt from every section beats a long one from the first;
#   * the preferences get the next 2 KB, so a long list of nicknames in
#     front of them cannot take their place;
#   * the rest is spent in document order.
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
    LC_ALL=C awk -v budget="$budget" -v preferences=2048 '
        function take(i) {
            if (keep[i]) return
            keep[i] = 1
            used += len[i]
        }
        function fits(i) { return keep[i] || used + len[i] <= room }
        # Whether a line, in lower case, says to leave something be. The
        # apostrophes are spelled as bytes: both kinds, in the C locale.
        function hushed(low) {
            return (low ~ /(^|[^a-z])(not|never|no|stop|quit|without)([^a-z]|$)/ \
                    || low ~ /n(\047|\342\200\231)t([^a-z]|$)/) \
                && low ~ /(^|[^a-z])(rais|bring|report|suggest|propos|offer|recommend|flag|mention|surfac|ask|alert|notif|warn|remind|nag|tell|hear|check|watch|problem|fault|issue|concern)/ \
                || low ~ /(^|[^a-z])(ignor|intention|deliberate|on purpose|leave[^.]* alone)/
        }
        {
            line[NR] = $0
            len[NR] = length($0) + 1
            total += len[NR]
            if (/^#+ /) {
                if (/^## /) head = NR
                near = NR
                item = NR
                opens = 1
            } else if (!/^[ \t]*$/) {
                if (head && !first[head]) first[head] = NR
                if (head && tolower(line[head]) ~ /preference/) preferred[NR] = 1
                # Part of what stands above it, or something of its own.
                if (!(item != near && (/^[ \t]/ || opens && /^([-*+]|[0-9]+[.)]) /))) {
                    item = NR
                    opens = (/:[*_]*[ \t]*$/ && !/^([-*+]|[0-9]+[.)]) /)
                }
                if (hushed(tolower($0))) settled[item] = 1
            }
            section[NR] = head
            under[NR] = near
            of[NR] = item
            if (near == NR && hushed(tolower($0))) settled[NR] = 1
        }
        END {
            if (NR == 0) exit
            if (total <= budget) {
                for (i = 1; i <= NR; i++) print line[i]
                exit
            }
            note = "_(memory excerpt trimmed to fit — `brain memory list` shows the whole document)_"
            room = budget - (length(note) + 1)

            for (i = 1; i <= NR; i++) {
                if (!settled[of[i]] && !settled[under[i]]) continue
                if (section[i]) take(section[i])
                if (under[i]) take(under[i])
                take(i)
            }
            for (i = 1; i <= NR; i++)
                if (section[i] == i && used + len[i] + len[first[i]] <= room) {
                    take(i)
                    if (first[i]) take(first[i])
                }
            for (i = 1; i <= NR; i++) {
                if (!preferred[i] || !fits(i)) continue
                preferences -= len[i]
                if (preferences < 0) break
                take(i)
            }
            for (i = 1; i <= NR; i++) {
                if (!fits(i)) break
                take(i)
            }
            for (i = 1; i <= NR; i++) if (keep[i]) print line[i]
            print note
        }
    ' "$file"
}

# What the generated part of the file may take, in bytes.
CONTEXT_BUDGET=30000

# The three largest sections of the file and their sizes, for the log. The
# household's notes are left out, headings and all.
largest_sections() {
    LC_ALL=C awk '
        /^<!-- bruh:user-notes:start -->$/ { notes = 1 }
        /^## Available Directories$/ { memory = 0 }
        !notes && !memory && /^## / { name = substr($0, 4) }
        /^## Learned Home Knowledge$/ { memory = 1 }
        !notes { size[name] += length($0) + 1 }
        /^<!-- bruh:user-notes:end -->$/ { notes = 0 }
        END { for (name in size) print size[name] "\t" name }
    ' "$1" | sort -rn | head -3 \
        | awk -F '\t' '{ printf "%s%s (%d bytes)", (NR > 1 ? ", " : ""), $2, $1 }'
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

    # Integrations, counted: `.components` also names every platform of one
    # ("hue.light"), which is not an integration.
    local integration_count
    integration_count=$(echo "$ha_config" | jq -r 'if .components then
        [.components[] | select(contains(".") | not)] | length
        else "(lookup failed)" end' 2>/dev/null || echo "(lookup failed)")

    # Get all entity states
    local all_states
    all_states=$(api_get "/api/states" 2>/dev/null || echo '[]')

    # Count entities by domain
    local domain_counts
    domain_counts=$(echo "$all_states" | jq -r '
        [.[].entity_id | split(".")[0]] |
        group_by(.) |
        map({domain: .[0], count: length}) |
        sort_by(-.count) |
        map("\(.domain) \(.count)") | join(", ") |
        if . == "" then "(lookup failed)" else . end
    ' 2>/dev/null || echo "(lookup failed)")

    # The rooms, each with its id and how much is in it, so "the kitchen"
    # is a room this file knows and `get_areas` says what is there. Read
    # through the MCP server's own `get_areas` (siblings in /opt, the
    # dashboard inventory's arrangement) so there is one implementation of
    # "which room is this in", and a failed lookup says so rather than
    # reading as a house with no rooms.
    local area_map
    area_map=$(python3 - 2>/dev/null <<'PYEOF'
import sys
sys.path.insert(0, "/opt/ha-mcp-server")
MAX_AREAS = 40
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
        rows.append("  - {} (`{}`): {}".format(
            area.get("name") or area.get("area_id"), area.get("area_id"),
            len(area.get("entities") or [])))
    if len(areas) > MAX_AREAS:
        rows.append("  - ... and {} more".format(
            len(areas) - MAX_AREAS))
    print("\n".join(rows))
except Exception:
    sys.exit(1)
PYEOF
) || area_map="  - (lookup failed — use the get_areas MCP tool)"

    local automation_count
    automation_count=$(echo "$all_states" | jq -r 'if length > 0 then
        [.[] | select(.entity_id | startswith("automation."))] | length
        else "(lookup failed)" end' 2>/dev/null || echo "(lookup failed)")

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
checks it held. Say it is filed only when the answer gives a number. What you
learn later about a filed problem goes to the same issue with \`add_to\`. That needs the development loop on (⚙ › Features).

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
Instructions also turns them off on one device. When a change stands in for a
fix you filed with \`report_bug\`, start its block with the comment
\`/* brain:stands-in-for #N */\` (the issue's number), in either file: once an
update has that fix, brAIn suggests taking the block out. The server's behaviour and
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

- **Automations**: ${automation_count}. \`get_automations\` lists them, with the
  state and last run of each. Look there before suggesting one: it may
  already exist.
- **Integrations**: ${integration_count}. \`get_registry\` (integrations) lists them.

## Installed Add-ons

${addon_list}

## Dashboards

${dashboard_list}

Dashboard rules:
- **Always pass \`url_path\`** (from \`list_dashboards\` or the inventory
  above) when reading or updating a dashboard; the default dashboard is the
  literal \`"default"\`. Confirm before saving to a never-saved default —
  that takes manual control of it permanently (\`take_control: true\`).
- **Never use raw Lovelace transport**: do not call \`lovelace/config\`,
  \`lovelace/config/save\`, or \`lovelace/config/delete\` over WebSocket or
  REST. Use \`get_dashboard\` (MCP) to read, \`edit_dashboard\` to change part of
  one, and \`brain.update_dashboard\` / \`brain.restore_dashboard\` to write
  a whole one — they validate and back up.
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
- \`brain note "<title>" "<body>"\` - Leave a note in Insights › Notes (markdown; \`-\` reads the body from stdin). For something longer than a reply that the household should find again: notes are kept as a running list, newest first. A question in the body cannot be answered: ask the one thing only the household can say with \`--ask "<question?>"\`, naming what it is about, and up to four \`--option "<answer>"\`. One written before today says so with \`--written YYYY-MM-DD\`. A note that turned out wrong is corrected with \`brain note --replace <id> "<title>" "<body>"\` (it keeps its place, date and question), never with a second note beside it; \`--list\` prints the ids, \`--remove <id>\` takes one off, only when the household asks or it is a duplicate you left, and \`--restore <id>\` undoes the last change
- \`brain own [-r] <path...>\` - Make a file under /config (or /addon_configs, /share, /media) writable for you when Home Assistant or another add-on saved it as root
- \`brain doctor\` - End-to-end diagnostic (MCP, auth, listeners, CLI smoke tests)
- \`brain login\` - Same as \`ha login\` (sign in, --status, --share)

**Other**
- \`persist-install apk|pip <packages>\` - Install packages that survive a restart. It needs root and you are not root:
  give the person the command to run in a root shell in the terminal (\`Ctrl-b\` then \`c\`)

There is no backup command. Home Assistant's own backups cover the config;
\`brain undo\` covers the files you edit.

## Areas

Each with its id and how many entities it holds; \`get_areas\` names them.

${area_map}

## MCP Server

The Home Assistant MCP server is active. **Look for its tool before a shell
command or a guess**: each one says what it takes and when to use it. What
there is, by what somebody asks for:

- **The house now and before**: \`get_entity_state\`, \`get_history\`,
  \`get_statistics\`, \`explain_change\` and \`get_activity\` (who or what
  changed something), \`get_automation_trace\`, \`get_error_log\`,
  \`render_template\`, \`get_registry\` (areas, floors, labels, devices,
  entities, integrations, users)
- **What brAIn has measured here, before guessing**: \`what_is_normal\`,
  \`room_physics\`, \`appliance_status\`, \`house_rhythm\`, \`door_habits\`,
  \`habits\`. One that has not measured yet says so.
- **What brAIn knows and has said**: \`recall\` (facts about the home),
  \`search_conversations\`, \`get_findings\`, \`notification_history\`,
  \`get_health\`
- **Something to do once**, after a delay, at a time or for a while:
  \`timed_action\`. Never write an automation, make a helper or \`sleep\` in a
  shell for one.
- **Something that repeats or waits for something** is an automation. When
  the person asks for one, write it; \`simulate_automation\` says how often it
  would have fired. For a new standing rule you may also offer brAIn's own
  replay: \`call_service\` domain \`brain\`, service \`intent\`, data
  \`{"sentence": "..."}\` puts it in front of them as a card to accept.
- **Plans and lists**: \`calendar_events\`, \`calendar_add\`, \`todo_lists\`,
  \`todo_edit\`, only when a person asks: they are the household's, not a
  place for brAIn's own notes.
- **What the voice assistants and HomeKit reach**: \`assistant_exposure\`,
  \`set_assistant_exposure\`
- **The other BRUH add-ons**, each one's tools listed while it is installed:
  \`minecraft_*\`, \`label_printer_status\` and \`print_label\`, \`bright_*\`,
  \`bambu_*\`, \`garden_*\`, \`cooking_*\`, \`twinkly_*\`, \`cast_*\`, \`boxes_*\`,
  \`photos_*\`, \`igor_*\`, \`browser_*\`. They answer in the add-on's own
  sentence: repeat it. Start something only when a person asks. An add-on's database has
  one writer, the add-on: never edit it any other way. **Buying is always two steps**: a
  browser errand builds the cart, and only when the person has heard it and
  says to buy does \`browser_purchase\` follow.

## Registry Management — BRUH Power Tools

For anything that would normally be clicked through Settings, use the
\`brain.*\` admin services: areas, floors, labels, entities, devices,
integrations, helpers, zones, persons, users, blueprints, dashboards,
statistics, categories, repairs, backups and updates. They are validated,
admin-gated and go through HA's own registry APIs. **Never edit
\`/config/.storage\` by hand instead.**

Look up ids with \`get_registry\`, find the service with \`get_services\` and
its fields with \`get_service_details\` (domain \`brain\`, and the service),
then \`call_service\` it, with \`return_response: true\` when it answers with
data. Example: domain \`brain\`, service \`rename_entity\`, data
\`{"entity_id": ["light.shelly_abc"], "name": "Kitchen Ceiling"}\`.

- Their names say what they do: \`create_area\`, \`add_device_to_area\`,
  \`add_label\`, \`rename_entity\`, \`set_entity_aliases\` (its voice
  names), \`hide_entity\`, \`rename_device\`, \`disable_integration\`, \`create_helper\`, \`create_zone\`,
  \`create_person\`, \`import_blueprint\`, \`create_dashboard\`,
  \`add_dashboard_resource\`, \`create_repair_issue\`, \`import_statistics\`,
  \`delete_orphaned_entities\` and more like them.
- How an entity is shown has its own tools: \`set_device_class\`,
  \`show_switch_as\`, \`stop_showing_switch_as\`, \`set_sensor_display\`.
- Every destructive service takes \`dry_run: true\`: preview first, then act on
  what was reviewed, never blind. Ask before deleting anything non-trivial or
  disabling a device, an integration or a user.
- \`change_entity_id\` does not rewrite what uses the old id: its answer lists
  the automations, scripts, scenes, templates and dashboard cards. Update them,
  then run \`find_orphaned_references\`. It carries HomeKit Bridge lists over to
  the new id. Tell the household every \`warning\` in its answer or its dry run
  before anything else: an entity kept away from Siri may have become reachable.
- For a safe-mode restart use \`homeassistant.restart\` with \`safe_mode: true\`.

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

    # Every session in /config reads all of it, so it has a size to stay
    # under. The household's own notes are theirs and do not count.
    local size
    size=$(($(wc -c < "$target") - $(printf '%s' "$user_notes" | wc -c)))
    if [ "$size" -gt "$CONTEXT_BUDGET" ]; then
        bashio::log.warning "$OUTPUT_FILE is $((size / 1000)) KB without your own notes, over the $((CONTEXT_BUDGET / 1000)) KB it should stay under; every session reads all of it. Largest: $(largest_sections "$target")"
    fi
}

# Run generation
generate_context
