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

Notes are kept as a running list, newest first, beside the weekly
report. Use one for something longer than a reply that the household
should be able to find again; the Notes tab counts it as new.
EOF2
    exit "${1:-0}"
}

case "${1:-}" in
    help|--help|-h) usage ;;
esac
[ $# -ge 2 ] || usage 1
title="$1" text="$2"
shift 2
ask="" written="" options=()
while [ $# -gt 0 ]; do
    [ $# -ge 2 ] || usage 1
    case "$1" in
        --ask) ask="$2" ;;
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
python3 - "$title" "$body_file" "$payload_file" "$ask" "$written" ${options[@]+"${options[@]}"} <<'PYBODY'
import json
import sys

with open(sys.argv[2], encoding="utf-8", errors="replace") as fh:
    body = fh.read()
with open(sys.argv[3], "w", encoding="utf-8") as out:
    json.dump({"title": sys.argv[1], "body": body, "ask": sys.argv[4],
               "written": sys.argv[5], "options": sys.argv[6:]}, out)
PYBODY

reply=$(curl -s -m 100 -w '\n%{http_code}' -X POST \
    -H 'Content-Type: application/json' --data-binary "@${payload_file}" \
    "${PANEL}/api/notes" 2>/dev/null)
code="${reply##*$'\n'}"
body="${reply%$'\n'*}"

if [ -z "$code" ] || [ "$code" = "000" ]; then
    echo -e "${RED}The panel is not answering on ${PANEL}.${NC}" >&2
    echo -e "${DIM}Is the add-on running? (brain doctor checks this)${NC}" >&2
    exit 1
fi
if [ "$code" != "200" ]; then
    echo -e "${RED}Not kept: ${body:-the panel answered ${code}}${NC}" >&2
    exit 1
fi
echo "Kept. It is in Insights › Notes, by the day it was written."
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
