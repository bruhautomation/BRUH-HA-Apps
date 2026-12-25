#!/bin/bash
# ============================================================================
# fetch.sh — sourced by the scripts that download something at a start
# ----------------------------------------------------------------------------
# curl prints a line for every try that fails, also when the next one works, so
# those stay out of the log. The script that asked says once, in its own words,
# what a failure means; fetch_why has the reason.
#
#   fetch <curl arguments> <address>   the body on stdout, or in the -o file;
#                                      curl's exit code
#   fetch_why                          "example.org answered 503", or nothing
#                                      when the last fetch worked
#   fetch_gone                         whether the address itself was refused
#                                      (404 and the like), so that asking again
#                                      later will not help
#
# A site that does not answer is given up after about a minute, tries included;
# one that sends takes as long as it takes, unless the caller says --max-time.
# ============================================================================

# A file, because most callers run fetch in a subshell.
FETCH_ANSWER="$(mktemp)"
trap 'rm -f "${FETCH_ANSWER}"' EXIT

fetch() {
    local rc=0 said code at
    curl -fsSL --retry 3 --retry-delay 2 --retry-max-time 60 --connect-timeout 15 \
        --speed-limit 1000 --speed-time 30 \
        -w '%{stderr}\n%{http_code} %{url_effective}' "$@" 2>"${FETCH_ANSWER}" || rc=$?
    said="$(tail -n 1 "${FETCH_ANSWER}")"
    code="${said%% *}" at="${said#* }"
    if [ "${rc}" -eq 0 ]; then
        : > "${FETCH_ANSWER}"
    else
        printf '%s\n' "${rc}" "${code}" "${at}" "${!#}" > "${FETCH_ANSWER}"
    fi
    return "${rc}"
}

# Line $1 of the last failure: 1 curl's exit code, 2 the site's answer,
# 3 the address that gave it, 4 the address that was asked for.
fetch_answer() { sed -n "${1}p" "${FETCH_ANSWER}"; }

fetch_why() {
    local rc host
    rc="$(fetch_answer 1)"
    host="$(fetch_answer 3)"
    host="${host#*://}" host="${host%%[/?#]*}" host="${host##*@}"
    case "${rc}" in
        '') ;;
        1|3) printf 'that is not an address to download from' ;;
        22) printf '%s answered %s' "${host}" "$(fetch_answer 2)" ;;
        28) printf '%s did not answer in time' "${host}" ;;
        5|6|7) printf '%s could not be reached' "${host}" ;;
        *) printf 'the download from %s did not finish' "${host}" ;;
    esac
}

fetch_gone() {
    case "$(fetch_answer 1) $(fetch_answer 2)" in
        '22 408'|'22 429') return 1 ;;
        '22 4'??) return 0 ;;
        *) return 1 ;;
    esac
}
