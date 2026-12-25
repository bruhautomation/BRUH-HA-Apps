#!/bin/bash

# brain-learn — run a study session: a bounded agentic pass whose
# deliverable is KNOWLEDGE, not a dashboard card.
#
# Claude mines the registry, live state, history, and long-term statistics
# for one topic and emits:
#   - durable facts        -> the memory inbox, for the consolidator
#   - anything broken      -> the findings inbox, for the panel's Findings tab
#   - up to 3 hypotheses   -> pending guesses awaiting a yes/no
#   - a short field report -> printed, and kept as the topic's last report
#
# Facts never bypass the inbox, so a bad study session can't corrupt the
# memory document: the consolidator's checks still gate everything.
#
# A curriculum tracks when each topic was last studied, so `brain learn`
# with no argument picks whatever has gone stalest.
#
# Usage:
#   brain learn                 Study the stalest topic
#   brain learn energy          Study a named topic
#   brain learn --list          Show the curriculum and when each was studied
#   brain learn "<free text>"   Study something not in the curriculum

set -uo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
DIM='\033[2m'
NC='\033[0m'

# Background invocations lose the environment run.sh set up. Sourced here,
# above every `${BRAIN_*:-default}` below, because an option read into a local
# name before the source keeps the fallback for the life of the process — the
# value lands afterwards and nothing looks at it again. Study sessions reach
# this script two ways (the watcher, which exports these already, and a direct
# `/learn` from the terminal, which does not), so only one of the two routes
# ever honoured the study timeout.
if [ -r /data/.brain_env ]; then
    # shellcheck disable=SC1091
    . /data/.brain_env
fi

MEMORY_DIR="${BRAIN_MEMORY_DIR:-/config/.brain/memory}"
INBOX_DIR="$MEMORY_DIR/inbox"
HYPOTHESES_FILE="$MEMORY_DIR/hypotheses.jsonl"
CURRICULUM_FILE="$MEMORY_DIR/curriculum.json"
FINDINGS_INBOX="${BRAIN_FINDINGS_INBOX:-/config/.brain/findings/inbox}"
REPORTS_DIR="$MEMORY_DIR/reports"
MEMORY_FILE="$MEMORY_DIR/memory.md"

# A turn cap is a runaway GUARD and never a budget, and this script shipped
# without one: a study session ran uncapped, on the global model, for up to
# half an hour. Depth really is the deliverable here — it reads the
# registry, then history for a dozen entities, then long-term statistics —
# so the cap has to be far past anything a real session needs, which is
# what makes it invisible to the sessions it is not for. What it catches is
# the one it IS for: a run looping on a tool that keeps failing, spending
# the account's whole window on nothing, with only the wall clock between
# it and 1800 seconds of that.
#
# It is not an add-on option, for the reason the three that were options
# are gone: the only two settings for a number like this are wrong. What
# bounds a run's cost in a way people have an intuition about is the wall
# clock, and that is what the Configuration tab still asks for.
#
# 0 means uncapped and is deliberately still reachable — the watcher passes
# a request's own cap through this name, and somebody who knows they want
# an unbounded session can say so. A session that trips the cap is LANDED
# (brain-landing.sh) rather than thrown away: resumed with two turns and
# told to file what it has, so the cap costs a partial result and never the
# whole run.
STUDY_MAX_TURNS="${BRAIN_LEARN_MAX_TURNS:-60}"
TIMEOUT="${BRAIN_LEARN_TIMEOUT:-1800}"
# The model plan exports a per-job name beside the per-tier ones; this reads
# it, and falls back through the name this script has always taken to the
# global one. Three names, one order, and the most specific wins — a study
# session is the longest-running unattended Claude call the add-on makes,
# so which model it runs on is exactly the thing worth being able to set
# without moving every other run with it.
MODEL="${BRAIN_MODEL_STUDY:-${BRAIN_LEARN_MODEL:-${BRAIN_MODEL:-}}}"
MEMORY_BUDGET=4000
# A study finding's source title: "Study: " and the run's short name (#1854).
STUDY_TITLE_CHARS=40
# The hypothesis queue is deliberately tiny: a long list of open questions
# is what made the old design unusable.
MAX_OPEN_HYPOTHESES="${BRAIN_MAX_HYPOTHESES:-3}"

# topic-id|Human label|what to actually look at
CURRICULUM=(
    "naming|Naming and areas|How entities, areas, and floors are named and organised; which names are inconsistent or misleading."
    "presence|Occupancy rhythms|When the house is occupied, when people wake and sleep, weekday vs weekend patterns."
    "energy|Energy patterns|Baseline consumption, the biggest consumers, unusual draw, and how usage varies by day and season."
    "climate|Comfort and climate|How temperature and humidity behave per room, which rooms drift, how heating and cooling actually run."
    "devices|Device reliability|Which devices go unavailable, drop off, report implausible values, or have failing batteries."
    "automations|Automation behaviour|Which automations fire often, which never fire, and which appear to fight each other."
    "lighting|Lighting habits|Which lights are used, when, at what brightness, and which are effectively unused."
)

usage() {
    cat << 'EOF'
brain learn — study the home and write down what it finds

Usage:
  brain learn                 Study whatever has gone stalest
  brain learn <topic>         Study a named topic
  brain learn "<free text>"   Study something off-curriculum
  brain learn --list          Show the curriculum

Topics: naming, presence, energy, climate, devices, automations, lighting

A session reads live state, history, and long-term statistics, then files
durable facts into the memory inbox, anything broken onto the Findings
tab, and at most a few hypotheses for you to confirm. Nothing it finds
reaches the memory document without going through the usual consolidation
checks.
EOF
    exit "${1:-0}"
}

resolve_claude() {
    if [ -n "${BRAIN_CLAUDE_BIN:-}" ]; then
        echo "$BRAIN_CLAUDE_BIN"
    elif [ -x /usr/local/bin/claude-run ]; then
        echo "/usr/local/bin/claude-run"
    elif [ "$(id -u)" = "0" ] && command -v su-exec > /dev/null 2>&1; then
        echo "su-exec claude /root/.local/bin/claude"
    else
        echo "claude"
    fi
}

topic_field() {  # topic_field <id> <1=label|2=brief>
    local id="$1" field="$2" entry
    for entry in "${CURRICULUM[@]}"; do
        if [ "${entry%%|*}" = "$id" ]; then
            case "$field" in
                1) echo "$entry" | cut -d'|' -f2 ;;
                2) echo "$entry" | cut -d'|' -f3 ;;
            esac
            return 0
        fi
    done
    return 1
}

last_studied() {  # epoch seconds, 0 if never
    [ -s "$CURRICULUM_FILE" ] || { echo 0; return; }
    jq -r --arg t "$1" --arg f "${2:-ts}" '.[$t][$f] // 0' "$CURRICULUM_FILE" 2>/dev/null || echo 0
}

# `ts` is a session that ended well, `tried` one that started, and `fails`
# how many have started since the last that ended well.
record_studied() {
    local topic="$1" field="${2:-ts}" now
    now=$(date +%s)
    mkdir -p "$MEMORY_DIR"
    local existing='{}'
    [ -s "$CURRICULUM_FILE" ] && existing=$(cat "$CURRICULUM_FILE")
    printf '%s' "$existing" | jq --arg t "$topic" --arg f "$field" --argjson ts "$now" \
        '.[$t] = ((.[$t] // {}) | .[$f] = $ts
                  | .fails = (if $f == "tried" then (.fails // 0) + 1 else 0 end))' \
        > "${CURRICULUM_FILE}.tmp" 2>/dev/null \
        && mv "${CURRICULUM_FILE}.tmp" "$CURRICULUM_FILE"
}

cmd_list() {
    echo -e "${CYAN}Curriculum${NC}"
    echo ""
    local entry id label ts
    for entry in "${CURRICULUM[@]}"; do
        id="${entry%%|*}"
        label=$(echo "$entry" | cut -d'|' -f2)
        ts=$(last_studied "$id")
        if [ "${ts:-0}" -gt 0 ] 2>/dev/null; then
            printf "  %-12s %-24s ${DIM}studied %s${NC}\n" "$id" "$label" \
                "$(date -d "@$ts" '+%b %d' 2>/dev/null || echo '?')"
        else
            printf "  %-12s %-24s ${YELLOW}never studied${NC}\n" "$id" "$label"
        fi
    done
    echo ""
    echo -e "Study one with: ${CYAN}brain learn <topic>${NC}"
}

# A topic whose last session ended badly waits behind the others: this long
# after one failure, twice that after two, four times after three or more.
# That last is longer than a topic that worked waits for its next turn (one a
# week over the whole curriculum), so one that keeps failing cannot keep
# taking the others' weeks.
RETRY_AFTER_S=$((13 * 86400))

# The stalest topic: never-studied first, then oldest.
pick_stalest() {
    local best="" best_ts="" best_wait="" entry id ts tried fails rest wait now
    now=$(date +%s)
    for entry in "${CURRICULUM[@]}"; do
        id="${entry%%|*}"
        ts=$(last_studied "$id")
        tried=$(last_studied "$id" tried)
        [ -z "${ts//[0-9]/}" ] || ts=0
        [ -z "${tried//[0-9]/}" ] || tried=0
        fails=$(last_studied "$id" fails)
        case "$fails" in
            0|1) rest=$RETRY_AFTER_S ;;
            2)   rest=$((RETRY_AFTER_S * 2)) ;;
            *)   rest=$((RETRY_AFTER_S * 4)) ;;
        esac
        wait=0
        [ "$tried" -gt "$ts" ] && [ $((now - tried)) -lt "$rest" ] && wait=1
        if [ -z "$best" ] || [ "$wait" -lt "$best_wait" ] \
            || { [ "$wait" -eq "$best_wait" ] && [ "$ts" -lt "$best_ts" ]; }; then
            best="$id"
            best_ts="$ts"
            best_wait="$wait"
        fi
    done
    echo "$best"
}

# Counted over the guesses somebody is being ASKED: one they dismissed is
# still open — it comes back — and does not hold a slot while it sleeps,
# which is `hypotheses.budget`'s count, so the panel and a study session
# agree about how many more a run may propose.
open_hypothesis_count() {
    [ -s "$HYPOTHESES_FILE" ] || { echo 0; return; }
    jq -s --argjson now "$(date +%s)" \
        '[.[] | select(.status == "open" and ((.snoozed_until // 0) <= $now))] | length' \
        "$HYPOTHESES_FILE" 2>/dev/null || echo 0
}

case "${1:-}" in
    --list|list)     cmd_list; exit 0 ;;
    help|--help|-h)  usage ;;
esac

# ---------------------------------------------------------------------------
# Resolve the topic
# ---------------------------------------------------------------------------
topic_id=""
topic_label=""
topic_brief=""

if [ $# -eq 0 ]; then
    topic_id=$(pick_stalest)
    topic_label=$(topic_field "$topic_id" 1)
    topic_brief=$(topic_field "$topic_id" 2)
    echo -e "${DIM}No topic given — studying the stalest: ${topic_label}${NC}" >&2
elif topic_label=$(topic_field "$1" 1 2>/dev/null) && [ -n "$topic_label" ]; then
    topic_id="$1"
    topic_brief=$(topic_field "$topic_id" 2)
else
    # Free-text topic: still studied, just not tracked in the curriculum.
    topic_id=""
    topic_label="$*"
    topic_brief="$*"
fi

panel_dir="${BRAIN_PANEL_DIR:-/opt/panel}"
# What nobody may be asked any more holds no slot (`hypotheses.py`).
[ ! -s "$HYPOTHESES_FILE" ] || BRAIN_HYPOTHESES_FILE="$HYPOTHESES_FILE" \
    python3 "$panel_dir/hypotheses.py" 2>/dev/null || true
open_count=$(open_hypothesis_count)
remaining=$((MAX_OPEN_HYPOTHESES - open_count))
[ "$remaining" -lt 0 ] && remaining=0

memory=""
if [ -s "$MEMORY_FILE" ]; then
    # Cut on a line, never mid-fact (or mid-character).
    memory=$(head -c "$MEMORY_BUDGET" "$MEMORY_FILE")
    if [ "$(wc -c < "$MEMORY_FILE")" -gt "$MEMORY_BUDGET" ]; then
        memory=$(printf '%s\n' "$memory" | sed '$d')
    fi
fi

hypothesis_rule="You may propose up to ${remaining} hypotheses."
if [ "$remaining" -eq 0 ]; then
    hypothesis_rule="The homeowner already has ${open_count} guesses waiting on them. Propose NO hypotheses this run — return an empty list."
fi

prompt=$(cat << PROMPT
You are studying one aspect of a home in order to LEARN it. Your output is
knowledge, not advice and not a report for its own sake.

TOPIC: ${topic_label}
WHAT TO LOOK AT: ${topic_brief}

Today is $(date -u +%Y-%m-%d).

What you already know about this household:
<<<MEMORY
${memory:-(nothing recorded yet)}
MEMORY

Investigate with the Home Assistant tools: the registries for structure,
current state for a snapshot, history for recent behaviour, and long-term
statistics for patterns over weeks. Look for what is TRUE of this specific
house and would still be true next month.

Then output ONE JSON object and nothing else — no prose, no code fences:

{
  "topic": "what you studied, in two to five words",
  "report": "2-4 sentences a person would actually want to read",
  "facts": ["durable, specific, one sentence each"],
  "findings": [{"text": "what is broken", "detail": "the entity, the number, when it started", "fix": "the specific change that would resolve it", "severity": "info|warning|serious|critical", "fixable": true, "entity_id": "sensor.example", "seen": [{"entity": "sensor.example", "what": "what history, the logbook, a trace or its state showed", "when": "when"}], "change": {"automation": "the automation to change, by its name", "condition": "the condition to add to it, in words"}}],
  "hypotheses": [{"ask": "a guess you are fairly confident of, phrased so it can be answered yes or no", "fact": "the same guess as one plain statement, filed as it stands when the answer is yes"}]
}

Rules for "topic":
- A short name for what this session studied ("Bedroom heating", "Laundry
  routine"), shown as the source of anything it files. Never the request
  as it was asked, and never a sentence.

Rules for "facts":
- Durable properties of this home, not the current snapshot. "The dryer
  draws ~3 kWh per cycle" is a fact; "the dryer is on" is not.
- Specific and checkable. No advice, no recommendations, no hedging.
- Never restate something already in the memory above.
- Omit rather than pad. Zero facts is a valid, honest result.

Rules for "findings":
- Things that are BROKEN and have an owner: a dead or dying battery, a sensor
  that stopped reporting, a device stuck unavailable, an automation that can
  never fire, two automations fighting. Not observations — a work list.
- Specific and checkable: name the entity, the number, and since when. "Some
  batteries are low" is not a finding.
- "fixable" is true only when software could make the change (editing config,
  renaming an entity, calling a service). Anything needing hands in the
  physical world — batteries, re-pairing, power-cycling — is false.
- "fix" is ONE step, already chosen: never "either … or …", "if not, …",
  "also confirm …" or "if needed". Read what settles it, then write the
  step that follows. It leads with the change that resolves the finding;
  a side step (a reload, a restart, a check afterwards) comes after that
  change, never in its place.
- "seen" is what you READ that shows it happening, one row per occurrence:
  a reading with its time, a stretch of history, a logbook line or an
  automation's trace. For something that HAPPENS (two automations fighting,
  a light switched back, a sensor flipping) it is a time it happened; an
  automation's configuration shows what could happen, never what did. A
  finding you did not see happen has an empty "seen": it is filed as a
  guess for the homeowner to confirm, not as a problem.
- A count ("flipped 150 times in 8 hours") is a finding only beside the
  same entity's usual count over the week before it, and "detail" gives
  both figures.
- Two automations fighting: "change" names the ONE automation to change,
  by the name Home Assistant shows for it, and the condition to add to it
  in words ("only when the Movie night scene is not active"); "fix" says the
  same. Leave "change" out of every other finding.
- Name automations, entities and devices by the names Home Assistant shows
  for them, never by an id, a file or a tool: the household reads these.
  Call a device what its device registry entry (model and maker) says it
  is, never what its name or the sensors behind it suggest; a device other
  devices report through is a hub or gateway, and a finding about it says
  what stopped working with it.
- Omit rather than pad. Most study sessions find nothing broken.

Rules for "hypotheses":
- ${hypothesis_rule}
- Only things you genuinely believe and that would change how you read
  this home. "ask" is phrased for a yes/no answer: "The garage fridge is
  meant to run 24/7 — right?" "fact" says the same as a statement, never a
  question: "The garage fridge runs 24/7."
- Never ask an open-ended question, and never ask what the data can tell
  you on its own.

Investigate as deeply as the topic deserves — there is no prize for
finishing early. But if you sense you are running low on room, STOP
investigating and emit the JSON with what you have. A partial result that
lands is worth far more than a thorough one that gets cut off, because a
truncated run files nothing at all.
PROMPT
)

turn_args=()
if [ "${STUDY_MAX_TURNS:-0}" -gt 0 ] 2>/dev/null; then
    turn_args=(--max-turns "$STUDY_MAX_TURNS")
fi

claude_cmd=$(resolve_claude)
echo -e "${CYAN}Studying: ${topic_label}${NC}" >&2
echo -e "${DIM}This runs a bounded agentic session and may take a minute…${NC}" >&2

# Name the session up front so the Chats rail can file the transcript this
# leaves behind under Study. A study session is a study session however it
# was asked for — by you here, or by the watcher on the panel's behalf.
#
# Both libraries are looked for in /opt/scripts and then beside this script,
# which is where a checkout runs it from.
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)
brain_lib() {  # brain_lib <file> -> its path, or nothing
    local f
    for f in "/opt/scripts/$1" "${here:-.}/$1"; do
        [ -r "$f" ] && { printf '%s' "$f"; return 0; }
    done
    return 1
}
session_args=()
learn_session=""
if lib=$(brain_lib brain-run-source.sh); then
    # shellcheck disable=SC1091
    . "$lib"
    learn_session=$(brain_new_session study)
    [ -n "$learn_session" ] && session_args=(--session-id "$learn_session")
fi
# A run that ends on a turn cap is landed on that session (see the
# library); without a session there is nothing to resume and the run keeps
# the ending it had.
if lib=$(brain_lib brain-landing.sh); then
    # shellcheck disable=SC1091
    . "$lib"
fi
# The hypothesis queue has three writers in three processes and this is one
# of them; the lock is what stops an append landing inside the window
# between the panel's read and its rename, where it is silently lost. Not
# finding the library is not a reason to refuse a study session, so the
# fallback runs the same block unlocked — which is what this did before the
# library existed.
if lib=$(brain_lib brain-memory-lock.sh); then
    # shellcheck disable=SC1091
    . "$lib"
fi
if ! command -v brain_with_store_lock > /dev/null 2>&1; then
    brain_with_store_lock() { shift; "$@"; }
fi

# stderr is kept, not swallowed: a study session can fail for more than
# one reason (timeout, auth, rate limit, an old CLI rejecting a flag) and
# the last line of stderr is what tells them apart.
err_file=$(mktemp 2>/dev/null || echo "/tmp/brain-learn-err.$$")

# A study session READS the house and writes nothing itself: every fact it
# finds is filed below, by this script, out of the JSON it returned. So it
# runs with the analyst's own tool set — the one `engine.run_analyst` uses
# for the same reason, unattended work that must not act on a home.
#
# The lists are read from `engine.py` rather than copied here, because two
# answers to "what may an unattended run touch" is the drift that lets an
# acting tool reach one of them. If they cannot be read the run is refused
# rather than made with no restriction: a study that cannot be scoped is
# not a study that should run with Bash and Write.
tool_args=()
if perms=$(BRAIN_PANEL_DIR="$panel_dir" python3 - <<'PYTOOLS' 2>/dev/null
import os
import sys
sys.path.insert(0, os.environ.get("BRAIN_PANEL_DIR", "/opt/panel"))
try:
    import engine
except Exception:
    raise SystemExit(1)
allow, deny = engine.ANALYST_TOOLS, engine.ANALYST_DENIED
if not allow or not deny:
    raise SystemExit(1)
print(",".join(allow))
print(",".join(deny))
PYTOOLS
); then
    allow_list=$(printf '%s' "$perms" | sed -n '1p')
    deny_list=$(printf '%s' "$perms" | sed -n '2p')
    tool_args=(--allowedTools "$allow_list" --disallowedTools "$deny_list")
    if lib=$(brain_lib brain-mcp-scope.sh); then
        # shellcheck disable=SC1090
        . "$lib"
        # shellcheck disable=SC2086
        brain_mcp_scope $claude_cmd
        tool_args+=("${BRAIN_MCP_ARGS[@]}")
    fi
else
    echo "Cannot read the analyst's tool lists from ${panel_dir}/engine.py;" >&2
    echo "refusing to run a study session with no restriction." >&2
    exit 1
fi

run_study() {
    # shellcheck disable=SC2086
    printf '%s' "$prompt" | timeout "$TIMEOUT" \
        $claude_cmd -p "${turn_args[@]}" "${tool_args[@]}" "$@" \
        ${MODEL:+--model "$MODEL"} 2>"$err_file"
}

# `if ! output=$(...)` cannot see the exit code: inside the branch $? is
# the *negation's* status, always 0 — so 124 was never 124, every failure
# retried a full (expensive) second session, and the messages below were
# unreachable. Capture rc directly.
rc=0
study_started=$(date +%s)
[ -n "$topic_id" ] && record_studied "$topic_id" tried
output=$(run_study "${session_args[@]}") || rc=$?
# An older CLI rejects --session-id outright — usage text and a non-zero
# exit. The label is optional; the study session is not. Only that failure
# earns the retry: re-running a session that timed out or hit a rate limit
# doubles the cost of the most expensive kind of run in the add-on.
if [ "$rc" -ne 0 ] && [ "${#session_args[@]}" -gt 0 ] \
    && grep -qi "unknown option\|unrecognized option" "$err_file" 2>/dev/null; then
    session_args=()
    learn_session=""   # a CLI without --session-id has no --resume either
    rc=0
    output=$(run_study) || rc=$?
fi
# A session that ended on a turn cap (STUDY_MAX_TURNS, or the CLI's
# own ceiling) is landed rather than reported: resumed on its session with
# two turns and told to emit the JSON with what it has, inside whatever is
# left of the wall clock the session was given. A landing that fails leaves
# the run's own ending below.
if [ -n "$learn_session" ] && command -v brain_hit_turn_cap > /dev/null 2>&1 \
    && brain_hit_turn_cap "$output" "$err_file"; then
    echo -e "${DIM}Ran out of room — landing the session with what it has found…${NC}" >&2
    # shellcheck disable=SC2086
    if landed=$(brain_land "$learn_session" "$((TIMEOUT - ($(date +%s) - study_started)))" \
            "$err_file" -- $claude_cmd -p "${tool_args[@]}" ${MODEL:+--model "$MODEL"}); then
        output="$landed"
        rc=0
    fi
fi
# One journal row per session, from the process that ran it (see
# brain-run-source.sh): what makes a study run count, report when it fails
# and nudge the usage reading. A session that exited 0 and answered no JSON
# is recorded below, where that is known.
study_journal() {
    command -v brain_journal_record > /dev/null 2>&1 || return 0
    brain_journal_record study "$1" --stderr "$err_file" \
        --run-id "$learn_session" ${MODEL:+--model "$MODEL"} \
        --duration "$(( $(date +%s) - study_started ))" "${@:2}"
}
if [ "$rc" -ne 0 ]; then
    study_journal "$rc"
    if [ "$rc" -eq 124 ]; then
        echo -e "${RED}Study session ran past its ${TIMEOUT}s limit and was stopped.${NC}" >&2
        echo -e "${DIM}Nothing was written. Raise BRAIN_LEARN_TIMEOUT for deeper sessions.${NC}" >&2
    else
        err_line=$(grep -v '^[[:space:]]*$' "$err_file" 2>/dev/null | tail -n 1 | cut -c1-200)
        echo -e "${RED}Study session failed (Claude exited ${rc})${err_line:+ — ${err_line}}.${NC}" >&2
        echo -e "${DIM}Nothing was written.${NC}" >&2
    fi
    rm -f "$err_file"
    exit 1
fi

# Tolerate a stray code fence even though we asked for none.
json=$(printf '%s' "$output" | sed -e 's/^```\(json\)\?$//' -e 's/^```$//' \
    | jq -c 'if type == "object" then . else empty end' 2>/dev/null | head -1)

if [ -z "$json" ]; then
    study_journal 0 --error "unparseable: the session answered with no JSON object"
    rm -f "$err_file"
    echo -e "${RED}Study session returned something unparseable — nothing written.${NC}" >&2
    exit 1
fi
study_journal 0
rm -f "$err_file"

report=$(printf '%s' "$json" | jq -r '.report // ""')
# What a finding says it came from. A curriculum topic has its own name; a
# free-text one is the person's request as they typed it, which is never a
# title (#1854), so it is the run's own short name for what it studied
# (at most STUDY_TITLE_CHARS) — and only "Study" when the run gave none,
# gave a sentence rather than a name, or gave the request back.
study_title="Study: ${topic_label}"
if [ -z "$topic_id" ]; then
    run_topic=$(printf '%s' "$json" | jq -r --arg asked "$topic_label" \
        --argjson max "$STUDY_TITLE_CHARS" '
        (.topic // "") | tostring | gsub("\\s+"; " ") | ltrimstr(" ")
        | rtrimstr(" ") | rtrimstr(".")
        | . as $t
        | if $t == "" or ($t | length) > $max or ($asked | ascii_downcase | startswith($t | ascii_downcase))
          then "" else $t end' 2>/dev/null)
    study_title="Study${run_topic:+: ${run_topic}}"
fi
mapfile -t facts < <(printf '%s' "$json" | jq -r '(.facts // [])[]' 2>/dev/null)
# Each guess stays JSON, for the same reason: the question that is asked and
# the statement a Yes files are two things. A bare string is the question.
mapfile -t hypotheses < <(printf '%s' "$json" | jq -c '(.hypotheses // [])[]
    | if type == "object" then {ask: (.ask // ""), fact: (.fact // "")}
      else {ask: ., fact: ""} end | map_values(tostring)
    | select(.ask | test("[^\\s]"))' 2>/dev/null)
# Findings stay JSON per line: unlike a fact, a finding is a record with a
# severity and a proposed fix, and flattening it to a sentence loses both.
# A finding is raised only on what the run SAW happen (#2493): one with no
# "seen" row is a guess, put to the homeowner as a hypothesis — never a
# problem filed on a reading of configuration ("these two automations could
# fight"). Decided from the field, never from the words.
mapfile -t findings < <(printf '%s' "$json" \
    | jq -c '(.findings // [])[] | select((.text // "") != "")
        | select([(.seen // [])[]? | objects
                  | select(((.what // "") | tostring) != "")] | length > 0)' \
    2>/dev/null)
mapfile -t unseen < <(printf '%s' "$json" \
    | jq -c '(.findings // [])[] | select((.text // "") != "")
        | select([(.seen // [])[]? | objects
                  | select(((.what // "") | tostring) != "")] | length == 0)
        | (.text | tostring | gsub("\\s+"; " ") | rtrimstr(" ")
           | rtrimstr(".")) | {ask: (. + " — right?"), fact: (. + ".")}' 2>/dev/null)
hypotheses+=("${unseen[@]}")

# ---------------------------------------------------------------------------
# File the results. Facts go to the inbox — never straight to memory.md.
# ---------------------------------------------------------------------------
now=$(date +%s)
written=0
if [ "${#facts[@]}" -gt 0 ]; then
    mkdir -p "$INBOX_DIR"
    inbox_file="$INBOX_DIR/${now}-study-${topic_id:-adhoc}.jsonl"
    for fact in "${facts[@]}"; do
        [ -n "${fact//[[:space:]]/}" ] || continue
        jq -cn --arg fact "$fact" --arg source "study:${topic_id:-adhoc}" \
            --argjson ts "$now" \
            '{"ts": $ts, "source": $source, "fact": $fact, "confidence": "medium"}' \
            >> "$inbox_file"
        written=$((written + 1))
    done
fi

# Findings go to their own inbox on the shared volume, swept by the panel's
# Findings tab. Same hand-off shape as the memory inbox, and for the same
# reason: a study session is on the CLI side and must not need the panel to
# be running to file what it found.
found=0
if [ "${#findings[@]}" -gt 0 ]; then
    mkdir -p "$FINDINGS_INBOX"
    findings_file="$FINDINGS_INBOX/${now}-study-${topic_id:-adhoc}.jsonl"
    for f in "${findings[@]}"; do
        [ -n "${f//[[:space:]]/}" ] || continue
        # The step for two automations fighting is the condition on the
        # one to change, by its name (#2493): composed from "change" when
        # the run gave both halves, so it is never a file or an id that
        # the card cannot show. What the run saw is the row's evidence.
        printf '%s' "$f" | jq -c --arg source "study:${topic_id:-adhoc}" \
            --arg title "$study_title" --argjson ts "$now" \
            '((.change // {}) | if type == "object" then . else {} end) as $c
             | (($c.automation // "") | tostring | gsub("^\\s+|\\s+$"; "")) as $auto
             | (($c.condition // "") | tostring | gsub("^\\s+|\\s+$"; "")
                | rtrimstr(".")) as $cond
             | {ts: $ts, source: $source, source_title: $title,
              text: (.text // ""), detail: (.detail // ""),
              fix: (if $auto != "" and $cond != ""
                    then "Add a condition to the “\($auto)” automation: \($cond)."
                    else (.fix // "") end),
              severity: (.severity // "warning"),
              fixable: (if .fixable == false then false else true end),
              entity_id: (.entity_id // ""),
              evidence: [(.seen // [])[]? | objects
                         | select(((.entity // "") | tostring) != "")
                         | {entity: (.entity | tostring),
                            value: ((.what // "") | tostring),
                            when: ((.when // "") | tostring)}]}' \
            >> "$findings_file" 2>/dev/null && found=$((found + 1))
    done
fi

# The read (what is already pending, and how much room is left) and the
# append are one decision over one view of the file, so they are inside the
# lock together. The cap is re-read here rather than reused from the count
# taken before the Claude call: that number is minutes old by now, and the
# panel or another session may have filled the queue while this one was
# thinking — which is exactly how a queue whose whole design is that it
# holds three comes to hold five.
#
# Each guess gets an id of its own (`ts`, moved forward past every one in the
# file): the panel settles a guess by it, and two that shared one meant a No
# to the second answered the first.
file_hypotheses() {
    local room open_now h ask ts rc
    open_now=$(open_hypothesis_count)
    room=$((MAX_OPEN_HYPOTHESES - open_now))
    [ "$room" -lt 0 ] && room=0
    for h in "${hypotheses[@]}"; do
        [ "$queued" -lt "$room" ] || break
        ask=$(printf '%s' "$h" | jq -r '.ask')
        [ -n "${ask//[[:space:]]/}" ] || continue
        # A Yes files a statement, so a guess that came without one is not
        # asked (`fact_words.states`: 3 says so, anything else could not tell).
        rc=0
        python3 "$panel_dir/fact_words.py" --states "$ask" \
            "$(printf '%s' "$h" | jq -r '.fact')" 2>/dev/null || rc=$?
        [ "$rc" != 3 ] || continue
        # Don't re-ask something already pending or already settled, whatever
        # its capitals and punctuation (hypotheses.py's `normalize`); one
        # brAIn withdrew for want of a statement was neither. Prints
        # the id to file it under, or nothing for one already asked.
        ts=$(cat "$HYPOTHESES_FILE" 2>/dev/null | jq -Rsr --arg t "$ask" --argjson now "$now" '
            def norm: tostring | ascii_downcase
                | gsub("[^\\p{L}\\p{M}\\p{N}_]+"; " ") | gsub("^ | $"; "");
            [split("\n")[] | fromjson? | objects] as $rows
            | if any($rows[] | select(.withdrawn | not);
                     (.text // "" | norm) == ($t | norm)) then empty
              else [$rows[] | (.ts // 0) | numbers | floor] as $used
                | first(range($now; infinite)
                        | select(. as $id | $used | index($id) | not))
              end' 2>/dev/null)
        [ -n "$ts" ] || continue
        printf '%s' "$h" | jq -c --arg topic "${topic_id:-adhoc}" --argjson ts "$ts" \
            '{"ts": $ts, "text": .ask, "topic": $topic, "status": "open"}
             + if .fact == "" then {} else {"fact": .fact} end' \
            >> "$HYPOTHESES_FILE" || continue
        queued=$((queued + 1))
        filed_guesses+=("$ask")
    done
}

queued=0
filed_guesses=()
if [ "${#hypotheses[@]}" -gt 0 ] && [ "$remaining" -gt 0 ]; then
    mkdir -p "$MEMORY_DIR"
    brain_with_store_lock "$HYPOTHESES_FILE" file_hypotheses
fi

if [ -n "$topic_id" ]; then
    record_studied "$topic_id"
fi

if [ -n "$report" ]; then
    mkdir -p "$REPORTS_DIR"
    printf '%s\n' "$report" > "$REPORTS_DIR/${topic_id:-adhoc}.md"
fi

# ---------------------------------------------------------------------------
# Tell the user what just happened
# ---------------------------------------------------------------------------
echo ""
[ -n "$report" ] && { echo -e "${CYAN}${topic_label}${NC}"; echo "$report"; echo ""; }

if [ "$written" -gt 0 ]; then
    echo -e "${GREEN}Learned ${written} thing(s)${NC} ${DIM}— queued for the next consolidation${NC}"
    for fact in "${facts[@]}"; do
        [ -n "${fact//[[:space:]]/}" ] && echo "  · $fact"
    done
else
    echo -e "${DIM}Nothing new learned this run.${NC}"
fi

if [ "$found" -gt 0 ]; then
    echo ""
    echo -e "${YELLOW}${found} problem(s) found${NC} ${DIM}— in Needs you in the panel${NC}"
    for f in "${findings[@]}"; do
        printf '  ! %s\n' "$(printf '%s' "$f" | jq -r '.text // ""')"
    done
fi

if [ "$queued" -gt 0 ]; then
    echo ""
    echo -e "${YELLOW}${queued} guess(es) waiting on you:${NC}"
    printf '%s\n' "${filed_guesses[@]}" | sed 's/^/  ? /'
    echo -e "  ${DIM}Answer with: brain memory confirm \"<text>\" / reject \"<text>\"${NC}"
elif [ "$remaining" -eq 0 ] && [ "${#hypotheses[@]}" -gt 0 ]; then
    echo ""
    echo -e "${DIM}Held back new guesses — ${open_count} are already waiting on you.${NC}"
fi
