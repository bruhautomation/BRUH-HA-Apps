#!/bin/bash

# brain — brAIn's own faculties: memory, learning, and undo.
#
# Home Assistant operations live under the sibling `ha` command; the split
# keeps "brain log" (which log?) from ever being a question someone has to
# ask. Each subcommand delegates to a script in /opt/scripts.
#
# Usage:
#   brain memory <action> [args]   Long-term home memory (add/list/edit/...)
#   brain findings <action> [args] The work list (list/fix/done/wrong/...)
#   brain learn [topic]            Run a study session on the home
#   brain ask "<question>"         One-shot question, same engine as the Ask card
#   brain undo [n]                 Review and revert Claude's file edits
#   brain own [-r] <path...>       Make a /config file writable by Claude (no sudo)
#   brain login                    Sign in to Claude (same as `ha login`)
#   brain check                    Run the house checks now (no Claude run)
#   brain tune "<q>" "<answer>"    Record how the household wants brAIn to be
#   brain note "<title>" "<body>"  Leave a note in Insights › Notes
#   brain note --list | --replace <id> ... | --remove <id> | --restore <id>
#   brain doctor [--json]          End-to-end diagnostic
#   brain doctor --deep            Every face, one real round trip each
#   brain doctor --rehearse        Plant defects, score the checks, clean up
#   brain doctor --sweep           Take out what a rehearsal left behind
#   brain report                   One redacted text file for a bug report
#   brain eval <what>              How brAIn's own judgement has held up
#   brain devloop [run|look]       File what brAIn gets wrong as issues (opt-in)
#   brain help                     This help

set -uo pipefail

SCRIPTS_DIR="${BRAIN_SCRIPTS_DIR:-/opt/scripts}"

CYAN='\033[0;36m'
RED='\033[0;31m'
NC='\033[0m'

usage() {
    cat << 'EOF'
brain — brAIn's own faculties

Usage:
  brain memory <action>          Long-term home memory
      add "<fact>"               Teach it something
      list                       Print what it knows
      edit                       Open the memory file in $EDITOR
      forget "<text>"            Drop a remembered line
      inbox                      Facts queued, not yet filed into memory
      log [n]                    What it learned recently
      history [n]                Every kept version of the document
      undo                       Go back one version (itself kept as a version)
      hypotheses                 Pending guesses awaiting your yes/no
      confirm "<text>"           Confirm a pending guess
      reject "<text>"            Reject a pending guess
      consolidate                Fold pending facts in now
      clear --confirm            Reset the document to an empty template
      export [file]              Everything learned, as one portable file
      import <file>              Fold an export back in

  brain findings <action>        What brAIn thinks is broken
      list                       Print the work list (default)
      fix <id>                   Let Claude fix one
      done <id> ["note"]         Mark one fixed by you
      wrong <id> ["note"]        Not a problem here — never raise it again
      ack <id>                   Acknowledge an automated fix
      snooze <id> [when]         hour | tomorrow | week | month | now

  brain learn [topic]            Study the home and write down what it finds
  brain ask "<question>"         Ask about the home (same engine as the Ask card)
  brain undo [n]                 Review and revert Claude's edits to /config
  brain own [-r] <path...>       Make a file under /config writable by Claude
                                 when Home Assistant saved it as root (also
                                 /addon_configs, /share, /media). The edit
                                 hooks do this by themselves; nobody needs
                                 to run sudo or chown
  brain check [list]             Run the house checks now — no Claude run,
                                 findings land in Needs you
  brain weekly [send]            The week's report: energy, findings, what was
                                 learned, and the one thing to do
  brain tune "<asked>" "<answer>"
                                 Record one thing the household said about
                                 how brAIn should be. Kept in ⚙ › Personality,
                                 where it can be removed
  brain note "<title>" "<body>"  Leave a note in Insights › Notes, kept
                                 with every earlier one, newest first.
                                 The body is markdown; - reads it from stdin.
                                 --ask "<question?>" and up to four --option
                                 "<answer>" ask the household one thing on it
  brain note --list              Every note with its id; --replace <id>
                                 "<title>" "<body>" corrects one, --remove <id>
                                 takes one off, --restore <id> undoes either
  brain doctor [--json]          End-to-end diagnostic of brAIn itself —
                                 free, and never calls Claude
  brain doctor --deep [--json]   Every face of brAIn, one real round trip
                                 each: a plain Claude run, the analyst's
                                 tools, a chat turn, an automation task,
                                 Assist, memory, findings and one fix.
                                 Spends about five Claude turns; only ever
                                 runs when you ask for it
  brain doctor --rehearse [--yes]
                                 Plant a few defects under a brain_test_
                                 prefix, run the checks and the analyst
                                 against them, score both, then remove
                                 everything. Asks first, and says exactly
                                 what it would create
  brain doctor --sweep           Take out anything named brain_test_* a
                                 rehearsal left behind. Creates nothing and
                                 spends nothing
  brain eval <what>              How brAIn's own judgement has held up
      outcomes                   What the Resident decided and what you did
                                 next, per producer and entity — free
      first_look                 Replay captured first looks against today's
                                 prompt and report agreement with what you
                                 did. Spends Claude runs, capped; changes
                                 nothing
  brain devloop [run|look]       The development loop (opt-in, ⚙ → Developer)
      run [stream]               Run every switched-on stream now, or one
      look "<topic>"             Investigate one thing, file what is found
  brain report [--no-names]      Write one redacted text file to
                                 /share/brain/reports (also in ⚙ → Diagnostics)
  brain login [--status|--share] Sign in to Claude, and share that login with
                                 other BRUH add-ons. Same command as `ha login`
                                 — it is listed here because the credential is
                                 brAIn's, not Home Assistant's, and this is
                                 where people look for it. Also on the panel:
                                 ⚙ Settings → Account.
  brain help                     This help

Home Assistant operations live under `ha` (ha log, ha reload, ha entity, ...).
EOF
    exit "${1:-0}"
}

# Run a script from /opt/scripts, or explain clearly if the image lacks it.
delegate() {
    local script="$1"; shift
    local path="${SCRIPTS_DIR}/${script}"
    if [ ! -f "$path" ]; then
        echo -e "${RED}Error: ${script} is not installed in this image${NC}" >&2
        exit 1
    fi
    # Exec the file itself so its shebang runs it: `bash "$path"` ignored
    # `#!/usr/bin/with-contenv bashio`, so any delegated script calling
    # bashio:: functions died with 127 on its first log line.
    if [ -x "$path" ]; then
        exec "$path" "$@"
    fi
    exec bash "$path" "$@"
}

[ $# -lt 1 ] && usage

action="$1"
shift

case "$action" in
    memory)     delegate brain-memory.sh "$@" ;;
    findings)   delegate brain-findings.sh "$@" ;;
    learn)      delegate brain-learn.sh "$@" ;;
    ask)        delegate brain-ask.sh "$@" ;;
    undo)       delegate brain-undo.sh "$@" ;;
    own)        delegate brain_own.py "$@" ;;
    check)      delegate brain-check.sh "$@" ;;
    weekly)     delegate brain-weekly.sh "$@" ;;
    tune)       delegate brain-tune.sh "$@" ;;
    note)       delegate brain-note.sh "$@" ;;
    doctor)
        # Plain `brain doctor` is unchanged: it is the free one, and the
        # two costed checks are a different script rather than a flag
        # inside it, so nothing about the free one can drift.
        case "${1:-}" in
            --deep|--rehearse|--sweep) delegate brain-doctor-deep.sh "$@" ;;
            *)                 delegate ha-selftest.sh "$@" ;;
        esac
        ;;
    report)     delegate brain-report.sh "$@" ;;
    eval)       delegate brain-eval.sh "$@" ;;
    devloop)    delegate brain-devloop.sh "$@" ;;
    login)      delegate ha-share-login.sh "$@" ;;
    help|--help|-h) usage ;;
    *)
        echo -e "${RED}Unknown subcommand: ${action}${NC}" >&2
        echo -e "Did you mean ${CYAN}ha ${action}${NC}? Home Assistant operations live there." >&2
        usage 1
        ;;
esac
