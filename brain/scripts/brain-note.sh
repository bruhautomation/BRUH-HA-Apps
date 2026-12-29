#!/bin/bash

# brain-note — implementation behind `brain note`.
#
# Leaves a note in Insights › Notes: something longer than a chat reply
# that the household should be able to find again (a review, a plan, what
# a long piece of work found). The panel owns the notes file, so this goes
# through its API on 8099, the same store the weekly report writes, and
# the note joins the running list beside every earlier one.
#
# Usage:
#   brain note "<title>" "<markdown body>"
#   brain note "<title>" -            (the body from stdin)
#   ... --ask "<question?>" [--option "<answer>"]... [--written YYYY-MM-DD]
#   brain note --list
#   brain note --replace <id> "<title>" "<markdown body>" [--ask ...]
#   brain note --remove <id>  |  brain note --restore <id>

set -uo pipefail

RED='\033[0;31m'
DIM='\033[2m'
NC='\033[0m'

PANEL="${BRAIN_PANEL_URL:-http://127.0.0.1:8099}"

usage() {
    cat << 'EOF2'
brain note — leave a note in Insights › Notes

Usage:
  brain note "<title>" "<body>"    The body is markdown
  brain note "<title>" -           Read the body from stdin

  --ask "<question?>"    One thing only the household can answer, naming
                         what it is about. It is answered on the note or in
                         Needs you, and the answer goes into memory
  --option "<answer>"    A short answer to press, up to four
  --written YYYY-MM-DD   The day it was written, for a note written before
                         today (one copied in from somewhere else)

  brain note --list      Every note with its id, newest first
  brain note --replace <id> "<title>" "<body>"
                         Correct a note. It keeps its place, its date and
                         its question; --ask gives it another question, and
                         --ask "" takes the question off
  brain note --remove <id>
                         Take a note off the list, with its open question
  brain note --restore <id>
                         Undo the last --replace or --remove of that note

Notes are kept as a running list, newest first, beside the weekly
report. Use one for something longer than a reply that the household
should be able to find again; the Notes tab counts it as new.
EOF2
    exit "${1:-0}"
}

case "${1:-}" in
    help|--help|-h) usage ;;
esac

# One call to the panel: call <method> <path> [curl arguments]. Leaves the
# answer in $body, and says why and ends the command when it is a refusal.
call() {
    local method="$1" path="$2" reply code
    shift 2
    reply=$(curl -s -m 100 -w '\n%{http_code}' -X "$method" "$@" \
        "${PANEL}/api/notes${path}" 2>/dev/null)
    code="${reply##*$'\n'}"
    body="${reply%$'\n'*}"
    if [ -z "$code" ] || [ "$code" = "000" ]; then
        echo -e "${RED}The panel is not answering on ${PANEL}.${NC}" >&2
        echo -e "${DIM}Is the add-on running? (brain doctor checks this)${NC}" >&2
        exit 1
    fi
    if [ "$code" != "200" ]; then
        echo -e "${RED}${refused}: ${body:-the panel answered ${code}}${NC}" >&2
        exit 1
    fi
}

# A note's id goes into the address, so it is only ever n and digits.
an_id() {
    [[ "${1:-}" =~ ^n[0-9]+$ ]] && return
    echo -e "${RED}Which note? Its id is in: brain note --list${NC}" >&2
    exit 1
}

body="" refused="Not kept" replacing=""
case "${1:-}" in
    --list)
        refused="Not read"
        call GET ""
        jq -r '.notes[] | "\(.id)  \(.written // (.at | strflocaltime("%Y-%m-%d")))  \(.title)"' <<< "$body"
        exit ;;
    --remove)
        [ $# -eq 2 ] || usage 1
        an_id "$2"
        refused="Not removed"
        call POST "/$2/remove"
        echo "Removed \"$(jq -r '.note.title' <<< "$body")\". To put it back: brain note --restore $2"
        exit ;;
    --restore)
        [ $# -eq 2 ] || usage 1
        an_id "$2"
        refused="Not put back"
        call POST "/$2/restore"
        echo "Put back \"$(jq -r '.note.title' <<< "$body")\" as it was before the last change."
        exit ;;
    --replace)
        [ $# -ge 4 ] || usage 1
        an_id "$2"
        refused="Not corrected"
        replacing="$2"
        shift 2 ;;
esac

[ $# -ge 2 ] || usage 1
title="$1" text="$2"
shift 2
ask="" asked="" written="" options=()
while [ $# -gt 0 ]; do
    [ $# -ge 2 ] || usage 1
    case "$1" in
        --ask) ask="$2" asked=1 ;;
        --option) options+=("$2") ;;
        --written) written="$2" ;;
        *) usage 1 ;;
    esac
    shift 2
done

body_file=$(mktemp) || exit 1
payload_file=$(mktemp) || { rm -f "$body_file"; exit 1; }
trap 'rm -f "$body_file" "$payload_file"' EXIT
if [ "$text" = "-" ]; then
    cat > "$body_file"
else
    printf '%s' "$text" > "$body_file"
fi

# The body goes through a file, never an argument or an environment
# variable: a long note is past the kernel's 128 KB cap on either.
python3 - "$title" "$body_file" "$payload_file" "$ask" "$written" "$asked" ${options[@]+"${options[@]}"} <<'PYBODY'
import json
import sys

with open(sys.argv[2], encoding="utf-8", errors="replace") as fh:
    body = fh.read()
with open(sys.argv[3], "w", encoding="utf-8") as out:
    # A correction that says nothing about the question leaves it alone.
    ask = {"ask": sys.argv[4]} if sys.argv[6] else {}
    json.dump({"title": sys.argv[1], "body": body, **ask,
               "written": sys.argv[5], "options": sys.argv[7:]}, out)
PYBODY

call POST "${replacing:+/$replacing}" \
    -H 'Content-Type: application/json' --data-binary "@${payload_file}"
id=$(jq -r '.note.id // ""' <<< "$body" 2>/dev/null)
if [ -n "$replacing" ]; then
    echo "Corrected ${id}, in its place. To put the earlier words back: brain note --restore ${id}"
else
    echo "Kept as ${id}. It is in Insights › Notes, by the day it was written."
fi
if [ -n "$ask" ]; then
    case "$(jq -r '.note.question.state // ""' <<< "$body" 2>/dev/null)" in
        open) echo "Its question waits for an answer there and in Needs you." ;;
        answered) echo "The household had already answered its question. $(jq -r '.note.question.answer' <<< "$body")" ;;
        not_applicable) echo "The household has said that question doesn't apply." ;;
        *) echo "Its question could not be asked, so it is only in the note's words." ;;
    esac
fi
left_out=$(jq -r '.left_out // 0' <<< "$body" 2>/dev/null)
if [ "${left_out:-0}" -gt 0 ] 2>/dev/null; then
    echo "Left out ${left_out} sentence(s) about something the household has closed (History › Ignored or Snoozed)."
fi
