"""The run journal — one line per thing brAIn asked Claude, or did itself.

Read the CLAUDE.md history and one pattern repeats: a silent fallback read
as the real thing, a stale value reported as fresh, a swallowed stderr, a
guard that refused without changing the next attempt. None were visible
from the test suite; all would have been visible from inside the add-on
if anything had been counting. This is the counting.

Every Claude run of any kind — an insight, an asked question, a fix, the
auth check, a chat turn — and every house-checks pass records one line:
who ran it, how long it took, what it cost, and how it ended, in a fixed
vocabulary of outcomes so a field report can say "3 of 12 insight runs in
the last day ended `unparseable`" rather than "cards sometimes don't
generate". Fallbacks are outcomes too, because a fallback nobody counts
is a fallback read as the real thing.

The file is ``/data/journal.jsonl``, capped by line count and rewritten
in place when it grows past the cap. Prompts and replies are never
written here — only the shape of what happened — and error text is
scrubbed of anything credential-shaped before it lands, because this
file is what ``brain report`` bundles for a GitHub issue.

Stdlib only.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time

import atomic_write

JOURNAL_FILE = os.environ.get("BRAIN_JOURNAL_FILE", "/data/journal.jsonl")
MAX_LINES = int(os.environ.get("BRAIN_JOURNAL_MAX_LINES", "2000"))
MAX_ERROR = 300

# The outcome vocabulary. A reader keys on these, so a new one is a new
# word for the docs, not a free-text field.
OUTCOMES = (
    "ok",            # it did what it was asked
    "timeout",       # the process was killed at its deadline
    "max_turns",     # the CLI stopped at --max-turns
    "unparseable",   # it answered, and the answer was not the shape asked for
    "auth",          # the credential was refused
    "denied",        # refused by a rule: the allow list, the camera policy
    "no_cli",        # the claude binary is missing
    "crash",         # the process exited non-zero with no envelope
    "fallback",      # a quieter path was taken instead of the one asked for
    "applied",       # a change was written to the house and verified there
    "healed",        # an overnight remediation made its one call
    "heal_failed",   # it made it and the call came back a failure
    "heal_skipped",  # it was refused before any call was made
    "rate_limited",  # the account's usage limit (or the API's rate limit) said wait
    "stopped",       # ended on purpose: the add-on stopping, or a person pressing Stop
    "error",         # anything else
)

# Which of those is a PROBLEM. Seven of the sixteen non-`ok` outcomes are
# not: `stopped` is a run ended on purpose (the add-on stopping, a person
# pressing Stop on their own chat), which is not the CLI failing anybody,
# `applied` and `healed` are successes, `heal_skipped` and `denied` are
# refusals doing their job, `fallback` is a quieter path that still
# produced a card, and `rate_limited` is the account saying "not now" —
# a window that resets, answered by the scheduler backing off rather than
# by a problem report per run, forty of which about one spent window is
# how the reports folder stops being opened.
#
# :func:`summary` used to decide this with ``outcome != "ok"``, and a
# successful overnight heal therefore arrived in ``failures`` — where
# `reports.faults` renders it, at the top of *what is wrong right now*,
# as ``Run (healing): ended healed`` with **no detail on it**, which is
# the fault shape nobody can act on. The row was already carrying the
# answer: `record` takes `ok` from the caller (healing passes
# ``ok=True``) and writes it down, and the summary read past it.
#
# The set lives here rather than in `reports.py`, which had its own copy
# and is the module that imports this one: two answers to "is this row a
# failure" is how a producer ends up in one list and not the other.
FAILURE_OUTCOMES = frozenset({
    "timeout", "crash", "unparseable", "auth", "no_cli", "error",
    "heal_failed", "max_turns",
})


def is_failure(row: dict) -> bool:
    """Whether this journal row is something that went wrong.

    ``ok`` is the authority, because it is the caller's own claim about
    its own run and the outcome word cannot always carry it: `healing`
    records ``healed`` with ``ok=True``. The outcome set is the floor
    under a row written before `ok` was on one, or by a caller that let
    it default.
    """
    if not isinstance(row, dict):
        return False
    if row.get("ok"):
        return False
    return outcome_of(row) in FAILURE_OUTCOMES


def outcome_of(row: dict) -> str:
    """The outcome word a row should be COUNTED under.

    The stored word, except an ``error`` whose own text is the account's
    usage limit: that is ``rate_limited`` written before `classify` knew the
    wording, or by a caller that wrote ``error`` itself. The row carries
    the answer either way — the `ok` rule — and a session limit counted as
    a failure is how one evening's limit read as "most Claude runs are
    failing" for the next 24 hours.
    """
    outcome = str(row.get("outcome") or "error")
    if outcome == "error" and _RATE_LIMITED_RE.search(str(row.get("error") or "")):
        return "rate_limited"
    return outcome


# The four fields only a Claude invocation can carry. A checks pass, a
# baseline build and an overnight heal are journal rows with no model
# behind them and set none of these; `engine._journal` sets all four where
# the envelope has them, and the chat sets its model and its turns.
RUN_FIELDS = ("tokens", "turns", "model", "run_id")


def is_claude_run(row: dict) -> bool:
    """Whether a model actually ran for this row.

    Asked by the usage tracker's nudge: the account's usage figure moves
    when a run spends tokens and at no other time, so a finished run is
    the one moment worth asking the endpoint about — and, because only a
    run mints the next access token from the refresh token, the one moment
    the credential is certain to be live.

    Keyed on the ROW and never on a list of source names: a source is a
    string a caller passes, so the set of names that mean "a model ran"
    would be a second place the answer lives, and the drift is invisible
    until a new producer is missing from it.

    Presence, not truthiness. `record` writes each of these keys only for
    a value it accepted, and a run that ended on its first turn writes
    ``turns: 0`` — which a truthiness test reads as no run at all.
    """
    if not isinstance(row, dict):
        return False
    return any(key in row for key in RUN_FIELDS)


_LOCK = threading.Lock()
# Who wants to hear about a row once it has landed. `server` registers the
# problem-report writer here so a failed run of ANY kind is reported without
# every caller of `record` having to remember to. Each listener runs in its
# own try: a listener that raised would fail the run it was told about, which
# is the one thing this module promises not to do.
_LISTENERS: list = []
_SECRET_RE = re.compile(
    r"(sk-ant-[A-Za-z0-9_\-]{8,}|Bearer\s+[A-Za-z0-9._\-]{8,}"
    r"|eyJ[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,})")


# How the CLI says the account cannot run anything right now: the
# subscription's "You've hit your limit · resets 3pm", its older "usage
# limit reached", the monthly spend cap, and the API's own 429 /
# `rate_limit_error` — including "Server is temporarily limiting
# requests", which is the API's limit and not the account's and is
# answered the same way, by waiting. A 529 is deliberately not here: an
# overloaded service is retried once inside the run (`engine.overloaded`).
#
# The subscription's message names its window in words the CLI changes
# ("your limit", "your 5-hour limit", "your weekly limit", "your Opus
# limit"), so it is read by its shape and not by the window's name: "hit
# your <a few words> limit", or a limit followed by the clause that says
# when it reopens ("… limit · resets 11:20pm"). The window was once a
# lowercase-letters-only class, and "5-hour" — a digit — fell through to
# `error`, which filed a fault per refused run and failed the sign-in
# check as "not signed in". Neither alternative crosses a sentence end.
_RATE_LIMITED_RE = re.compile(
    r"hit your\b[^.\n|]{0,40}?\blimit\b|\blimit\b[^.\n]{0,12}?\bresets\b|"
    r"usage limit|rate[ _-]?limit|"
    r"\b429\b|limiting requests|spend limit", re.IGNORECASE)

# When the subscription's limit says it reopens: "resets 11:20pm
# (America/New_York)", "resets 3pm", "resets Nov 18, 9am", and the older
# "Claude AI usage limit reached|<epoch seconds>".
_RESETS_RE = re.compile(
    r"\bresets\s+(?:at\s+|on\s+)?"
    r"(?:(?P<mon>[A-Za-z]{3,9})\.?\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?,?\s+"
    r"(?:at\s+)?)?"
    r"(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>[ap])?\.?m?\.?"
    r"(?:\s*\((?P<tz>[A-Za-z][A-Za-z0-9_+\-]*(?:/[A-Za-z0-9_+\-]+)*)\))?",
    re.IGNORECASE)
_RESETS_EPOCH_RE = re.compile(r"limit reached\s*\|\s*(\d{10})\b", re.I)
# A reset further out than this is a misread, not a window: the longest
# one a plan has is a week.
_RESET_HORIZON_S = 8 * 86400
# A refusal is journalled when its run ends, which can be seconds after the
# minute it names. A window that names no day never reopens a whole day
# later, so a time this recently past is the one that has just been.
RESET_JUST_PASSED_S = 3600


def limit_resets_at(text: str, now: float | None = None,
                    house_tz=None) -> float:
    """When the usage limit named in ``text`` reopens, as epoch seconds,
    or 0.0 when the text does not say (or says something unreadable).

    The clock is in the zone the message names, and in ``house_tz`` (a
    tzinfo; the process's local zone when None) when it names none. A time with no date is its next occurrence
    (0.0 when it has only just passed: the window is open again);
    a date with no year is this year's, or next year's once it has
    passed. Never raises."""
    import datetime as _dt
    now = time.time() if now is None else float(now)
    text = str(text or "")
    try:
        m = _RESETS_EPOCH_RE.search(text)
        if m:
            at = float(m.group(1))
            return at if now < at <= now + _RESET_HORIZON_S else 0.0
        m = _RESETS_RE.search(text)
        if not m:
            return 0.0
        hour, minute = int(m.group("h")), int(m.group("m") or 0)
        ap = (m.group("ap") or "").lower()
        if ap:
            if not 1 <= hour <= 12:
                return 0.0
            hour = hour % 12 + (12 if ap == "p" else 0)
        elif not m.group("m"):
            return 0.0  # "resets 3" is a number, not a time
        if hour > 23 or minute > 59:
            return 0.0
        zone = house_tz
        if m.group("tz"):
            from zoneinfo import ZoneInfo
            try:
                zone = ZoneInfo(m.group("tz"))
            except Exception:  # noqa: BLE001 — an unknown zone is the house's
                zone = house_tz
        here = (_dt.datetime.fromtimestamp(now, zone) if zone
                else _dt.datetime.fromtimestamp(now).astimezone())
        if m.group("mon"):
            month = _dt.datetime.strptime(m.group("mon")[:3].title(), "%b").month
            at = here.replace(month=month, day=int(m.group("day")), hour=hour,
                              minute=minute, second=0, microsecond=0)
            if at.timestamp() < now - 86400:
                at = at.replace(year=at.year + 1)
        else:
            at = here.replace(hour=hour, minute=minute, second=0,
                              microsecond=0)
            if now - RESET_JUST_PASSED_S < at.timestamp() <= now:
                return 0.0  # it has reopened, not in a day's time
            if at.timestamp() <= now:
                at += _dt.timedelta(days=1)
        stamp = at.timestamp()
    except Exception:  # noqa: BLE001 — an unreadable time is no time
        return 0.0
    return stamp if now < stamp <= now + _RESET_HORIZON_S else 0.0


def resting_text(error: str, now: float | None = None,
                 or_else: str = "Ask again later.") -> str:
    """What a person whose request the usage limit refused is told: when
    brAIn is back, on the house's clock, and not the limit as an error.
    ``or_else`` ends the sentence when ``error`` names no time this can
    read. The chat's, and voice's (`scripts/brain_run_journal.py`)."""
    import datetime as _dt
    import baselines  # noqa: PLC0415 — only this rare turn needs them
    import brief  # noqa: PLC0415

    now = time.time() if now is None else now
    try:
        tz, name = baselines.house_timezone()
    except Exception:  # noqa: BLE001 — the process's zone, then
        tz, name = None, ""
    back = limit_resets_at(error, now=now, house_tz=tz)
    if not back:
        return f"brAIn is resting: Claude's usage limit is reached. {or_else}"
    local = _dt.datetime.fromtimestamp(back, tz)
    when = brief.format_clock(local.hour, local.minute,
                              brief.clock_style("", name))
    if local.date() != _dt.datetime.fromtimestamp(now, tz).date():
        when = f"{local:%A} {when}"
    return (f"brAIn is resting until {when}: Claude's usage limit is "
            "reached. Ask again then.")


# 143 is 128 + SIGTERM (a CLI that handled the signal) and -15 is Python's
# spelling of a process the signal killed outright. Nothing in the panel
# sends an engine run TERM: its deadline is `subprocess.run`'s timeout,
# which kills with SIGKILL and arrives as `TimeoutExpired`, i.e. `timeout`.
# What does send it is the container stopping — s6 TERMs every process on
# an add-on stop or restart — and a run the add-on stopped is not a crash
# of the CLI. SIGKILL (137 / -9) stays `crash`: that is the OOM killer as
# often as anything, and is worth reading about.
_SIGTERM_EXIT_RE = re.compile(r"claude exited (?:143|-15)\b")


# A cloud account's own id in a log line or an error ("accountId: 884213",
# "customerId=CU-77812", `"user_id": "9f8e"`): not a credential, but it is
# the house's account with somebody, and it names nothing a person needs.
# The key and its separator are kept so the sentence still reads; the
# left edge refuses an entity id's tail (`sensor.user_id_badge`).
# `brain-report.sh`'s `redact()` carries the same rule, spelled for sed.
ACCOUNT_ID_RE = re.compile(
    r'(^|[^A-Za-z0-9_.])((?:account|user|customer|client|member|subscriber'
    r'|tenant)[_-]?id"?[ \t]*[:=][ \t]*"?)[A-Za-z0-9][A-Za-z0-9._@-]*', re.I)

# A credential nobody's product name gives away is recognised by the word
# that names it ("password: …", `appid=…`, `"code": "4821"`) or by where it
# sits (the login in a camera's url, a webhook's path). A value that is
# already blanked, or a plain word about the credential ("password: wrong",
# "token: expired"), stays, so the sentence still says what happened.
_PLAIN = (
    r"(?!\[redacted|\*{2}|!secret\b|!env_var\b|\{\{|/(?:data|config|opt|usr|home|root)\b|"
    r"(?:none|null|true|false|yes|no|on|off|unknown|unavailable|missing"
    r"|required|optional|invalid|expired|wrong|incorrect|empty|not|is|was"
    r"|str|string|refreshed|rejected|refused)(?:[\s\"',;.)\]}\\]|$))")
# The separator: `password=x`, `"password": "x"`, `'password': 'x'`, and
# the same inside a JSON string, where every quote carries a backslash.
_SEP = r"\\*[\"']?[ \t]*[:=][ \t]*"
# Words a person chooses the value of: any value counts.
_CHOSEN = (r"(?:pass(?:word|wd|phrase|code|wort|key)|loginpas|pwd|psk|secret"
           r"|kennwort|wachtwoord|contrase[\u00f1n]a|mot de passe|senha"
           r"|credential|webhook[_-]?id)s?")
# Words a machine makes the value of: it has to look made, so "token: 5" and
# a usage count stay.
_MADE = (r"(?:(?:api|app|access|private|encryption|network|security|secret"
         r"|consumer|licen[cs]e|local|auth|aes|bind|beacon|signing)[ _-]?key"
         r"|user_key|appid|token|auth[_-]?sig)")
_QUOTED_RE = re.compile(
    r"(?P<key>" + _CHOSEN + _SEP + r")(?P<q>\\*[\"'])" + _PLAIN
    + r"(?P<v>(?:(?!(?<!\\)(?P=q))[^\n])+)", re.I)
_CHOSEN_RE = re.compile(
    r"(?P<key>" + _CHOSEN + _SEP + r")" + _PLAIN
    + r"(?P<v>[^\s\"'<>,;\[\]{}\\&][^\s\"'<>]+[^\s\"'<>,;.)\]}])", re.I)
_MADE_RE = re.compile(
    r"(?P<key>" + _MADE + _SEP + r"\\*[\"']?)" + _PLAIN
    + r"(?!-?\d+\.\d|/(?:ssl|config|data|share|root|etc)/)"
    r"(?P<v>(?=[^\s\"'<>,;&]*[A-Za-z])(?=[^\s\"'<>,;&]*\d)[^\s\"'<>,;&)}\]\\]{8,}"
    r"|[^\s\"'<>,;&)}\]\\]{20,}|\[[^\]\n]{20,}\])", re.I)
# The same in quotes, where the value may hold any mark: a Tuya key does.
_MADE_QUOTED_RE = re.compile(
    r"(?P<key>" + _MADE + _SEP + r")(?P<q>\\*[\"'])" + _PLAIN
    + r"(?P<v>(?=[^\s,]{0,256}[A-Za-z])(?=[^\s,]{0,256}\d)(?!/(?:ssl|config|data|share|root|etc)/)"
    r"(?:(?!(?<!\\)(?P=q))[^\s]){8,512})(?=(?P=q))", re.I)
# A value of several words, unquoted, as a config line has it.
_LINE_RE = re.compile(
    r"^(?P<key>[ \t]*(?:-[ \t]+)?[\w.\-]{0,64}(?:password|passwd|passphrase|psk|pwd)"
    r"[ \t]*[:=][ \t]*)" + _PLAIN + r"(?P<v>[^\s\"'\[{|>&*!#,;=][^\n,;=#]*)", re.I | re.M)
# A door's or an alarm's code under the key `code`, as a service call has it:
# never a socket's closing code or one that comes with its own error text.
_CODE_KEY_RE = re.compile(
    r"(?P<key>(?:^|[{,(\[?&])[ \t]*(?:-[ \t]+)?\\*[\"']?code" + _SEP + r")(?P<q>(?:\\*[\"'])?)"
    r"(?!10[01]\d\b)(?P<v>\d{4,8})\b"
    r"(?!\\*[\"']?[ \t]*,[ \t]*\\*[\"']?(?:msg|message|error|reason|desc))", re.I | re.M)
_PLACE_RE = re.compile(
    r"(?P<key>(?<![A-Za-z])(?:latitude|longitude)" + _SEP + r"\\*[\"']?)"
    r"(?P<v>-?\d{1,3}(?:\.\d+)?)(?![\d.])"
    r"|(?P<key2>(?<![A-Za-z])(?:lat|lon|lng)" + _SEP + r")"
    r"(?P<v2>-?\d{1,3}\.\d{2,}(?!\d|\s*m?s\b))", re.I)


def _blank_value(m: re.Match) -> str:
    """The key kept, the value gone. A bare value after a quoted key is a
    JSON number: the word that replaces it is quoted, so the text stays
    readable as JSON."""
    got = m.groupdict()
    key = got["key"] or got.get("key2") or ""
    q = got.get("q") or ""
    bare = re.search(r"(\\*[\"'])[ \t]*[:=][ \t]*$", key) if not q else None
    if bare:
        return f"{key}{bare.group(1)}[redacted]{bare.group(1)}"
    return f"{key}{q}[redacted]"


_CREDENTIAL_RULES = (
    # The login in a url: rtsp://admin:pass@…, and a lone token before the @.
    # A port is digits up to the path, never up to the @.
    (re.compile(r"(?P<key>://)(?:[^\s/?#\"'<>@:]{0,128}:(?!\d{1,5}(?:[/?#\"',\s]|$))"
                r"[^\s\"'<>]{0,256}|(?=[^\s@]{0,256}\d)[A-Za-z0-9_\-]{16,256})@"),
     r"\g<key>[redacted]@"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*"
                r"PRIVATE KEY-----|\Z)", re.S), "[redacted]"),
    (_SECRET_RE, "[redacted]"),
    (re.compile(r"(authorization" + _SEP + r"\\*[\"']?)" + _PLAIN
                + r"(?:(?:basic|bearer|token|digest)[ \t]+)?" + _PLAIN
                + r"[^\s\"',}\\]{8,}", re.I), r"\1[redacted]"),
    (re.compile(r"\b((?i:basic|bearer))[ \t]+(?=[^\s\"',]*(?:\d|[a-z][A-Z]|=))"
                r"[A-Za-z0-9+/._~\-]{8,}={0,2}"), r"\1 [redacted]"),
    # Keys whose maker gives them a prefix.
    (re.compile(r"(?<![A-Za-z0-9])(?:sk-(?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{20,}"
                r"|AIza[A-Za-z0-9_\-]{30,}|GOCSPX-[A-Za-z0-9_\-]{16,}"
                r"|xox[abeoprs]-[A-Za-z0-9\-]{10,}|AKIA[A-Z0-9]{16}"
                r"|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
                r"|tskey-[a-z]+-[A-Za-z0-9\-]{12,}|glpat-[A-Za-z0-9_\-]{16,}"
                r"|\d{8,10}:[A-Za-z0-9_\-]{34,36}(?![A-Za-z0-9_\-]))"),
     "[redacted]"),
    # A made value with no name in front of it: 32 bytes in base64 (ESPHome's
    # and WireGuard's keys), a JSON object in base64 (a tunnel's token), and
    # one that only follows the word.
    (re.compile(r"(?<![A-Za-z0-9+/=])[A-Za-z0-9+/]{43}=(?![A-Za-z0-9=])"), "[redacted]"),
    (re.compile(r"\beyJ[A-Za-z0-9+/_\-]{40,}={0,2}"), "[redacted]"),
    (re.compile(r"(\b(?:key|token)[ \t]+)(?=[A-Za-z]*\d)(?=\d*[A-Za-z])[A-Za-z0-9]{24,}\b", re.I),
     r"\1[redacted]"),
    (re.compile(r"([\w-]{0,64}key" + _SEP + r"\\*[\"']?)[0-9a-f]{32,}\b", re.I),
     r"\1[redacted]"),
    (re.compile(r"(\bS[02]_[A-Za-z]+" + _SEP + r"\\*[\"']?)[0-9a-f]{32}\b", re.I),
     r"\1[redacted]"),
    (re.compile(r"(\b(?:set-)?cookie" + _SEP + r"\\*[\"']?)" + _PLAIN + r"[A-Za-z_][^\n\"'\\]+", re.I),
     r"\1[redacted]"),
    (re.compile(r"(\bingress_session=)[A-Za-z0-9]{16,}"), r"\1[redacted]"),
    # HomeKit's and Matter's pairing codes, which have a shape of their own.
    (re.compile(r"(?<![\w-])(?:\d{3}-\d{2}-\d{3}|\d{4}-\d{3}-\d{4})(?![\w-])"
                r"|\bMT:[A-Z0-9.\-]{12,}"), "[redacted]"),
    (re.compile(r"(/bot)\d{6,}:[A-Za-z0-9_\-]{20,}"), r"\1[redacted]"),
    # A url that is itself the key: whoever holds it can call it.
    (re.compile(r"(/api/webhook/)(?!\[redacted)[^\s\"'<>?),;\\]+"), r"\1[redacted]"),
    (re.compile(r"(hooks\.nabu\.casa/|hooks\.slack\.com/|ntfy\.sh/"
                r"|discord(?:app)?\.com/api/webhooks/)(?!\[redacted)"
                r"[^\s\"'<>),;\\]+", re.I),
     r"\1[redacted]"),
    (re.compile(r"(/private-)[0-9a-f]{16,}", re.I), r"\1[redacted]"),
    (re.compile(r"([?&](?:key|code|sig|signature|hash|sid|_sid|session|auth)=)"
                r"(?=[^\s&\"'<>]*\d)[A-Za-z0-9%_\-]{16,}", re.I), r"\1[redacted]"),
    (_LINE_RE, _blank_value),
    (_QUOTED_RE, _blank_value),
    (_CHOSEN_RE, _blank_value),
    (re.compile(r"(\bpass=)(?!\[redacted|\d{1,3}\b)" + _PLAIN + r"[^\s\"'<>,;&)}\]\\]{3,}", re.I),
     r"\1[redacted]"),
    (_MADE_QUOTED_RE, _blank_value),
    (_MADE_RE, _blank_value),
    # voluptuous: "expected str for dictionary value 'mqtt->password', got …"
    (re.compile(r"(\b(?:\w*pass(?:word|code|phrase)|\w*secret|\w*token|\w*api_key)"
                r"[\"'\]]+[.,]?[ \t]+got[ \t]+)" + _PLAIN + r"[^\n]+", re.I),
     r"\1[redacted]"),
    # In quotes straight after the word: "invalid password 'x' for admin".
    (re.compile(r"(\b(?:pass(?:word|phrase|code)|psk)[ \t]+([\"']))" + _PLAIN
                + r"(?![\w>-]*(?:password|passphrase|passcode|secret)\b)[^\"'\n]{4,64}(?=\2)", re.I),
     r"\1[redacted]"),
    # The same said as a sentence: "the password is Welcome2OurHouse!".
    (re.compile(r"(\bpass(?:word|code|phrase)[ \t]+(?:is|was)[ \t]+[\"']?)"
                r"(?=[^\s]*[A-Za-z])(?=[^\s]*\d)[^\s\"',;]{6,}", re.I),
     r"\1[redacted]"),
    # A door's or an alarm's code: digits after a word that names one.
    (re.compile(r"(?P<key>(?:(?:alarm|door|gate|garage|lock|entry|access|keypad|user"
                r"|guest|disarm|arm)[ _-]?(?:pin[ _-]?)?codes?|\bpin(?:[ _-]?codes?)?)"
                r"\\*[\"']?[ \t]*(?:[:=]|is|was)?[ \t]*)(?P<q>(?:\\*[\"'])?)\d{4,8}\b", re.I),
     _blank_value),
    (re.compile(r"([\"']code\\*[\"'][ \t]*:[ \t]*\\*[\"'])\d{4,8}(?=\\*[\"'])", re.I),
     r"\1[redacted]"),
    (_CODE_KEY_RE, _blank_value),
    (re.compile(r"(\b(?:dis)?arm(?:ed|ing)?\b[^\n]{0,60}\bcode[ \t]+|\b(?:un)?lock(?:ed|ing)?\b"
                r"[^\n]{0,60}\bcode[ \t]+)(?!10[01]\d\b)\d{4,8}\b", re.I), r"\1[redacted]"),
    (ACCOUNT_ID_RE, r"\1\2[redacted]"),
)
# An address on the internet, never one inside the house or a public DNS
# server's. The first half of an IPv6 one is the same for everything in it.
_PUBLIC_V4 = (
    r"(?!0\.|10\.|127\.|169\.254\.|172\.(?:1[6-9]|2\d|3[01])\.|192\.168\.|100\.(?:6[4-9]"
    r"|[7-9]\d|1[01]\d|12[0-7])\.|2(?:2[4-9]|[345]\d)\.|1\.1\.1\.1\b|1\.0\.0\.1\b"
    r"|8\.8\.(?:8\.8|4\.4)\b|9\.9\.9\.9\b)"
    r"(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\w]|\.\d)")
_PUBLIC_V6 = (
    r"(?<![\w:.])(?!2606:4700:47|2001:4860:48|2620:fe::)[23][0-9a-f]{3}:"
    r"(?=(?:[0-9a-f]{0,4}:){6}|[0-9a-f:]{0,34}::)[0-9a-f:]{2,34}(?![\w:])")
# Who and where: an e-mail, a phone number in a shape nothing else has, the
# home's coordinates, a street address with its words capitalised, and the
# house's own door on the internet.
_TEXT_RULES = _CREDENTIAL_RULES + (
    (re.compile(r"(?<![\w.\-])[\w\-]{1,63}(?:\.[\w\-]{1,63}){0,4}(\.(?:ui\.nabu\.casa|duckdns\.org"
                r"|ddns\.net|hopto\.org|no-ip\.org|dynu\.net|mooo\.com|myfritz\.net"
                r"|synology\.me|quickconnect\.to|tplinkdns\.com|ts\.net)\b)", re.I),
     r"[redacted]\1"),
    (_PLACE_RE, _blank_value),
    (re.compile(r"\b[\w.+%-]{1,64}(?:@|%40)(?!\dx\.)[\w-]{1,63}(?:\.[\w-]{1,63}){0,5}\.[A-Za-z]{2,}\b"), "[redacted]"),
    (re.compile(r"(?<![\w.])(?:\+[1-9]\d{0,2}[ .-]?(?:\(\d{1,4}\)[ .-]?)?\d{2,4}"
                r"(?:[ .-]?\d{2,4}){2,4}|\(\d{3}\)[ .-]?\d{3}[ .-]?\d{4}"
                r"|\d{3}[.-]\d{3}[.-]\d{4})(?![\w.]*\w)"), "[redacted]"),
    (re.compile(r"(\btel:)\+?\d[\d.\- ]{5,}\d", re.I), r"\1[redacted]"),
    (re.compile(r"(\bvin\b\\*[\"']?[ \t]*[:=]?[ \t]*\\*[\"']?)(?=[A-Z]*\d)[A-HJ-NPR-Z0-9]{17}\b", re.I),
     r"\1[redacted]"),
    # Home Assistant's line for a refused login names the caller twice, and
    # its name on the internet spells the address.
    (re.compile(r"(\bfrom[ \t]+)[^\s()]{1,253}[ \t]+\((?:" + _PUBLIC_V4 + "|" + _PUBLIC_V6
                + r")\)", re.I), r"\1[redacted]"),
    (re.compile(_PUBLIC_V6, re.I), "[redacted]"),
    # An address on the internet, where the words say it is one: the home's
    # own, or somebody's who signed in. A version has four parts too.
    (re.compile(r"((?:\b(?:ips?|host|addr|address|remote|peer|client)\b\\*[\"']?[ \t]*[:=(]?[ \t]*"
                r"\\*[\"']?|\b(?:login|authentication|connect(?:ion|ed|ing)?|request)\b[^\n]{0,60}?"
                r"\b(?:from|to)\b[^\n\d]{0,60}?|://))" + _PUBLIC_V4, re.I),
     r"\1[redacted]"),
    (re.compile(r"(?<![\d.])(?:-?\d{2,3}\.\d{4,}[ \t]*,[ \t]*-?\d{1,3}\.\d{4,}"
                r"|-?\d\.\d{4,}[ \t]*,[ \t]*-?\d{2,3}\.\d{4,})"), "[redacted]"),
    (re.compile(r"\b\d{1,6}[A-Za-z]?(?:[ \t]+(?!Google|Hard|Disk|Flash|State|USB)"
                r"[A-Z][a-z'\u2019-]+){1,3}[ \t]+(?:Street|St|Avenue|Ave|Road|Rd"
                r"|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Terrace|Close|Crescent"
                r"|Highway|Hwy|Parkway|Pkwy|Circle)\b\.?"), "[redacted]"),
)


def scrub(text: str, *, personal: bool = True) -> str:
    """Text with anything credential-shaped replaced, and what says who
    lives in this house or where. The one rule set: a report, a capture,
    an issue and a picture all read it. ``personal=False`` keeps the second
    half, for a page the household writes for somebody (the house book)."""
    text = str(text or "")
    for pattern, replacement in _TEXT_RULES if personal else _CREDENTIAL_RULES:
        text = pattern.sub(replacement, text)
    return text


def classify(result: dict, timeout_message: str = "") -> str:
    """The outcome word for an engine result envelope."""
    if result.get("ok"):
        return "ok"
    err = str(result.get("error") or "")
    low = err.lower()
    if timeout_message and err == timeout_message:
        return "timeout"
    if "timed out" in low or "timeout" in low:
        return "timeout"
    # The CLI's own verdict is on the envelope; the words are for a result
    # that arrived without one (a shell path's stderr, an older shape).
    if (result.get("meta") or {}).get("subtype") == "error_max_turns":
        return "max_turns"
    if ("turn limit" in low or "max_turns" in low or "max turns" in low
            or "ran out of room" in low):
        return "max_turns"
    if "cli not found" in low:
        return "no_cli"
    # Before the auth words: "usage limit" and "429" are a window, not a
    # credential, and the remedy for one is to wait — `_RATE_LIMITED_RE`
    # is the CLI's own wordings, the subscription's and the API's.
    if _RATE_LIMITED_RE.search(err):
        return "rate_limited"
    if ("authenticat" in low or "oauth" in low or "401" in low
            or "not logged in" in low or "invalid api key" in low):
        return "auth"
    if "not permitted" in low or "permission" in low and "denied" in low:
        return "denied"
    if _SIGTERM_EXIT_RE.match(low):
        return "stopped"
    if low.startswith("claude exited"):
        return "crash"
    if "unparseable" in low or "no json" in low:
        return "unparseable"
    return "error"


def on_record(fn):
    """Register ``fn(row)`` to be called after every recorded row. Returns
    ``fn`` so it can be used as a decorator; `off_record` removes it."""
    if fn not in _LISTENERS:
        _LISTENERS.append(fn)
    return fn


def off_record(fn) -> None:
    try:
        _LISTENERS.remove(fn)
    except ValueError:
        # Not registered, or already removed: the state this was asked
        # for is the state there is.
        pass


def _notify(row: dict) -> None:
    for fn in list(_LISTENERS):
        try:
            fn(row)
        except Exception:  # noqa: BLE001 — a listener may not fail the run
            logging.getLogger("brain.journal").debug(
                "journal listener %r raised", fn, exc_info=True)


def record(source: str, outcome: str, *, ok: bool | None = None,
           error: str = "", duration_s: float | None = None,
           model: str = "", tokens: int | None = None,
           turns: int | None = None, run_id: str = "",
           extra: dict | None = None, now: float | None = None) -> dict:
    """Append one line. Never raises: accounting must not fail the run.

    ``run_id`` is Claude Code's own session id for the invocation, which
    `engine._run_cli` mints and claims in `run_sources` before the run.
    Carrying it here is what lets a journal line, a capture file, a
    transcript and a Chats rail row be joined into one run rather than
    four ids nothing can put together.
    """
    if outcome not in OUTCOMES:
        outcome = "error"
    row: dict = {
        "ts": int(time.time() if now is None else now),
        "source": str(source or "")[:32],
        "outcome": outcome,
        "ok": bool(outcome == "ok") if ok is None else bool(ok),
    }
    if duration_s is not None:
        row["duration_s"] = round(float(duration_s), 1)
    if model:
        row["model"] = str(model)[:64]
    if isinstance(tokens, int) and tokens > 0:
        row["tokens"] = tokens
    if isinstance(turns, int) and turns >= 0:
        row["turns"] = turns
    if run_id:
        row["run_id"] = str(run_id)[:64]
    if error:
        row["error"] = scrub(error)[:MAX_ERROR]
    if extra:
        row["extra"] = {str(k)[:32]: (scrub(v)[:120] if isinstance(v, str) else v)
                        for k, v in list(extra.items())[:8]}
    try:
        _append(row)
    except OSError:
        # The journal is a diagnostic, and a diagnostic that takes down the
        # thing it diagnoses is worse than a missing line.
        pass
    if not is_shell_row(row):
        # A shell row meets the panel's handlers through `book_shell_rows`
        # and nowhere else: notified here as well, one run would be booked,
        # reported and counted twice.
        _notify(row)
    return row


def _append(row: dict) -> None:
    line = json.dumps(row, separators=(",", ":")) + "\n"
    with _LOCK:
        os.makedirs(os.path.dirname(JOURNAL_FILE) or ".", exist_ok=True)
        with open(JOURNAL_FILE, "a", encoding="utf-8") as fh:
            fh.write(line)
        # Cap by rewriting only when well past the limit, so an append is
        # an append and not a rewrite of two thousand lines every time.
        if _count_lines() > MAX_LINES + MAX_LINES // 4:
            rows = tail(MAX_LINES)
            atomic_write.write_text(
                JOURNAL_FILE,
                "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows))


def _count_lines() -> int:
    try:
        with open(JOURNAL_FILE, "rb") as fh:
            return sum(1 for _ in fh)
    except OSError:
        return 0


def tail(n: int = 50) -> list[dict]:
    """The newest ``n`` lines, oldest first. A torn line is skipped."""
    try:
        with open(JOURNAL_FILE, "r", encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()
    except OSError:
        return []
    out: list[dict] = []
    for line in lines[-n:] if n > 0 else lines:
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict):
            out.append(obj)
    return out


REFUSALS_TAIL = 4000


def _refused(hours: float, now: float) -> list[tuple[float, str]]:
    """``(when, what the account said)`` for every run it refused."""
    out = []
    for row in tail(REFUSALS_TAIL):
        try:
            ts = float(row.get("ts") or 0)
        except (TypeError, ValueError):
            continue
        if ts >= now - hours * 3600 and outcome_of(row) == "rate_limited":
            out.append((ts, str(row.get("error") or "")))
    return sorted(out)


def refusals(hours: float = 48.0, now: float | None = None) -> list[float]:
    """When the account's usage limit refused a run, newest last, over the
    last ``hours``: what lets a check tell a brAIn automation failing BECAUSE
    of the limit from one failing on its own (#1669)."""
    now = time.time() if now is None else now
    return [ts for ts, _said in _refused(hours, now)]


def standing_refusals(hours: float, now: float | None = None,
                      house_tz=None) -> list[float]:
    """The `refusals` whose window is still shut. One that says when its
    window reopens counts until then, and that opens the way for every
    refusal before it too; one that says no time counts for ``hours``."""
    now = time.time() if now is None else now
    # Read as from an hour before the refusal: one written a moment after the
    # time it names would otherwise read as naming none (`limit_resets_at`).
    rows = [(ts, limit_resets_at(said, ts - RESET_JUST_PASSED_S, house_tz))
            for ts, said in _refused(hours, now)]
    reopened = max((back for _ts, back in rows if 0 < back <= now), default=0.0)
    return [ts for ts, back in rows if back > now or (not back and ts > reopened)]


def summary(hours: float = 24.0, now: float | None = None) -> dict:
    """What happened in the window, by source and by outcome.

    ``{"hours", "runs", "by_source": {src: {outcome: n}}, "by_outcome":
    {outcome: n}, "tokens", "failures": [last few rows that went wrong]}``
    — the numbers a diagnostics bundle carries, and the numbers the
    Diagnostics section under ⚙ renders.

    ``failures`` is :func:`is_failure`'s set and not "everything that is
    not `ok`": five of the outcome words are successes and refusals, and
    counting them made the fault list open with a heal that worked.
    """
    now = time.time() if now is None else now
    cutoff = now - hours * 3600
    kept = tail(0)
    rows = [r for r in kept if int(r.get("ts") or 0) >= cutoff]
    by_source: dict[str, dict[str, int]] = {}
    by_outcome: dict[str, int] = {}
    tokens = 0
    failures: list[dict] = []
    failed_by_outcome: dict[str, int] = {}
    claude_failed = 0
    claude_failed_by: dict[str, int] = {}
    last_by_source: dict[str, str] = {}
    for r in rows:
        src = str(r.get("source") or "?")
        outcome = outcome_of(r)
        # The file is append-only and read oldest first, so the last word
        # written for a source is where that face stands now.
        last_by_source[src] = outcome
        by_source.setdefault(src, {})
        by_source[src][outcome] = by_source[src].get(outcome, 0) + 1
        by_outcome[outcome] = by_outcome.get(outcome, 0) + 1
        if isinstance(r.get("tokens"), int):
            tokens += r["tokens"]
        if is_failure(r):
            failures.append(r)
            failed_by_outcome[outcome] = failed_by_outcome.get(outcome, 0) + 1
            if is_claude_run(r):
                claude_failed += 1
                claude_failed_by[outcome] = claude_failed_by.get(outcome, 0) + 1
    return {
        "hours": hours,
        "runs": len(rows),
        # Rows a model actually ran for (`is_claude_run`) — the one
        # definition of "a Claude run" the status strip and ⚙ say. `runs`
        # is every journal line: checks passes, baseline builds, and the
        # summary row `_generate` writes beside the run it is about.
        "claude_runs": sum(1 for r in rows if is_claude_run(r)),
        "by_source": by_source,
        "by_outcome": by_outcome,
        # The newest outcome per source: whether a face that was failing
        # is STILL failing, which no count over the window can say.
        # Health reads it so a refusal the person has since fixed stops
        # being reported the moment the next run of that face works.
        "last_by_source": last_by_source,
        # The one figure here that is not the window's.
        "failed_in_a_row": _failed_in_a_row(kept),
        # `is_failure`'s count over the whole window, which `failures` (the
        # last ten) cannot give: health's rate is read off this, never off
        # "everything that is not ok".
        "failed": len(failures),
        "failed_by_outcome": failed_by_outcome,
        # The same count over `claude_runs` alone — the numerator for the
        # denominator a person reads. Health's "N of M runs did not
        # succeed" divides these two, so it is a fraction of one set: it
        # divided every failed row (a summary row beside each failed card
        # among them) by every journal line, and a brief reading "677 of
        # 721 runs failed" sat beside a Diagnostics count of 224 ok.
        "claude_failed": claude_failed,
        "claude_failed_by_outcome": claude_failed_by,
        "tokens": tokens,
        "failures": failures[-10:],
    }


def _failed_in_a_row(rows: list[dict]) -> dict[str, dict]:
    """Failures in a row per source, ``{src: {"n", "last"}}``, gone at its
    first run that works.

    Over every row the journal still holds and never a window of hours: a
    task that runs once a day would never add up to a run of failures, and
    failures with nothing after them would end by growing old, though
    nothing has worked. A refusal, a stop and the usage limit neither count
    nor clear it: none of them says whether the next one would work. Neither
    does a refused sign-in, which is a sentence of its own
    (`health._auth_runs`), nor the first run of a task that was tried twice.
    """
    streak: dict[str, dict] = {}
    for r in rows:
        src = str(r.get("source") or "?")
        extra = r.get("extra") if isinstance(r.get("extra"), dict) else {}
        if r.get("ok"):
            streak.pop(src, None)
        elif is_failure(r) and outcome_of(r) != "auth" and not extra.get("again"):
            seen = streak.setdefault(src, {"n": 0})
            seen.update(n=seen["n"] + 1, last=int(r.get("ts") or 0))
    return streak


# ---------------------------------------------------------------------------
# The shell half
# ---------------------------------------------------------------------------
#
# Study, the memory consolidator, the automation listener and the memory
# extractor all drive `claude -p` from a shell or a separate process, and
# none of them could reach `record`: so their failures filed no problem
# report, their runs nudged no usage reading, and their tokens were in
# neither the breakdown nor the estimate the budget falls back to — while
# CLAUDE.md said every Claude run of every kind recorded itself here.
#
# They reach it now through this file's own command line (`python3
# journal.py record …`), which appends the row and nudges the tracker from
# whichever process ran the model. What it cannot do from there is what
# only the panel's listeners do — a problem report, the usage ledger, the
# scheduler's rate-limit pause — so the row carries ``extra.shell`` and
# the panel books every such row it has not booked yet (`book_shell_rows`)
# on its scheduler tick, through the same listeners an in-process row
# meets. One row, written once, read by both halves.

# Beside the journal unless told otherwise, so anything that points the
# journal somewhere else (a test, a dev checkout) moves the mark with it.
SHELL_MARK_FILE = os.environ.get("BRAIN_SHELL_MARK_FILE", "")
# On a first boot with no mark, rows older than this are history rather
# than news: booking a week of them would file a week of reports at once.
SHELL_BACKLOG_S = 3600
# How far back the booking pass reads. A tick is a minute; a shell run is
# minutes. Two hundred rows is hours of a busy house.
SHELL_TAIL = 200
_SAFE_RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_SHELL_MEMORY_MARK: dict = {"ts": None, "n": 0}


def is_shell_row(row) -> bool:
    """A row the command line wrote, which the panel's listeners never saw."""
    return (isinstance(row, dict) and isinstance(row.get("extra"), dict)
            and row["extra"].get("shell") is True)


def _countable(usage) -> int:
    """`usage_store.tokens_from_meta`'s arithmetic, asked of one usage
    block. Imported rather than restated: two answers to "which fields
    count" is the drift that module's docstring is about."""
    try:
        import usage_store
        return int(usage_store.tokens_from_meta({"usage": usage}) or 0)
    except Exception:  # noqa: BLE001 — accounting never fails a run
        return 0


def envelope_of(text: str) -> dict:
    """The `--output-format json` result envelope out of a run's stdout,
    or ``{}``. The CLI prints one object; a stream prints one per line,
    and the result is the last of them."""
    text = (text or "").strip()
    if not text:
        return {}
    candidates = [text] + [line for line in reversed(text.splitlines())
                           if line.strip().startswith("{")]
    for chunk in candidates:
        try:
            obj = json.loads(chunk)
        except ValueError:
            continue
        if isinstance(obj, dict) and (obj.get("type") == "result"
                                      or "is_error" in obj
                                      or "subtype" in obj):
            return obj
    return {}


def transcript_tokens(run_id: str, roots: list[str] | None = None) -> int:
    """What a run with no envelope spent, read off the transcript the CLI
    left behind (``projects/<dir>/<run id>.jsonl``). Study reads its answer
    as text, so its runs carry no usage block —
    but the CLI wrote one per model call into the transcript, and a run
    nothing counted is a run the budget estimate reads as free.

    One call is written as several lines (one per content block) carrying
    the same message id and the same usage, so it is counted once per id.
    ``0`` for anything that cannot be read: an uncounted run is the state
    this was in before it existed.
    """
    if not run_id or not _SAFE_RUN_ID.match(run_id):
        return 0
    if roots is None:
        roots = [os.environ.get("CLAUDE_CONFIG_DIR") or "",
                 os.path.join(os.environ.get("HOME") or "", ".claude"),
                 "/data/home/.claude"]
    import glob
    seen_roots: set[str] = set()
    for root in roots:
        if not root:
            continue
        real = os.path.realpath(root)
        if real in seen_roots:
            continue
        seen_roots.add(real)
        for path in glob.glob(os.path.join(real, "projects", "*", run_id + ".jsonl")):
            usage_by_id: dict[str, dict] = {}
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as fh:
                    for n, line in enumerate(fh):
                        if n > 20000:
                            break
                        try:
                            obj = json.loads(line)
                        except ValueError:
                            continue
                        msg = obj.get("message") if isinstance(obj, dict) else None
                        if (not isinstance(msg, dict) or obj.get("type") != "assistant"
                                or not isinstance(msg.get("usage"), dict)):
                            continue
                        usage_by_id[str(msg.get("id") or n)] = msg["usage"]
            except OSError:
                continue
            total = sum(_countable(u) for u in usage_by_id.values())
            if total:
                return total
    return 0


def record_shell(source: str, exit_code: int, *, envelope: dict | None = None,
                 stderr_text: str = "", error: str = "",
                 run_id: str = "", model: str = "",
                 duration_s: float | None = None, extra: dict | None = None,
                 timeout_exit: int = 124, roots: list[str] | None = None) -> dict:
    """One shell run, judged the way `engine._run_cli` judges its own.

    The envelope is the authority when there is one — its `is_error`,
    `subtype`, `num_turns`, `session_id` and usage are the CLI's own
    account — and the exit status when there is not. 124 is `timeout`'s
    and says so by name, never "crash". A failure with no words of its
    own carries the CLI's last stderr line, because "claude exited 1" is
    the sentence that sends somebody to the wrong place. ``error`` is the
    caller's own verdict on a run that exited 0 and still failed it — a
    study session that answered with no JSON is `unparseable`, which no
    exit status can say.
    """
    env = envelope if isinstance(envelope, dict) else {}
    subtype = str(env.get("subtype") or "")
    turns = None
    tokens = 0
    if env:
        ok = (int(exit_code) == 0 and not env.get("is_error")
              and subtype in ("", "success"))
        err = "" if ok else str(env.get("result") or "")
        if not ok and not err:
            # An `error_max_turns` envelope carries no result: its words
            # are in `errors`, and failing that its subtype is the verdict.
            errors = env.get("errors")
            if isinstance(errors, list) and errors:
                err = "; ".join(str(e) for e in errors if e)[:MAX_ERROR]
            err = err or (f"the CLI ended {subtype}" if subtype
                          and subtype != "success" else "")
        if isinstance(env.get("num_turns"), int):
            turns = env["num_turns"]
        run_id = run_id or str(env.get("session_id") or "")
        tokens = _countable(env.get("usage"))
        if duration_s is None and isinstance(env.get("duration_ms"), (int, float)):
            duration_s = env["duration_ms"] / 1000.0
    else:
        ok = int(exit_code) == 0
        err = ""
    if error:
        ok, err = False, str(error)
    if not ok and not err:
        lines = [ln.strip() for ln in (stderr_text or "").splitlines() if ln.strip()]
        err = lines[-1] if lines else ""
    if not ok and int(exit_code) == int(timeout_exit):
        outcome = "timeout"
        err = err or f"timed out (exit {exit_code})"
    else:
        if not ok and not err:
            err = f"claude exited {exit_code}"
        outcome = classify({"ok": ok, "error": err, "meta": {"subtype": subtype}})
    if not tokens and run_id:
        tokens = transcript_tokens(run_id, roots)
    row_extra = {"shell": True, "exit": int(exit_code)}
    for key, value in (extra or {}).items():
        if key not in row_extra and len(row_extra) < 8:
            row_extra[key] = value
    row = record(source, outcome, ok=ok, error=err, duration_s=duration_s,
                 model=model, tokens=tokens or None, turns=turns,
                 run_id=run_id if _SAFE_RUN_ID.match(run_id or "") else "",
                 extra=row_extra)
    if is_claude_run(row):
        # The one listener that has to run where the model ran: the
        # tracker asks again after a run, and nothing else would tell it.
        try:
            import usage_store
            usage_store.nudge()
        except Exception:  # noqa: BLE001 — a nudge is freshness, not a duty
            pass
    return row


def _mark_path() -> str:
    return SHELL_MARK_FILE or os.path.join(
        os.path.dirname(JOURNAL_FILE) or ".", "journal-shell-mark.json")


def _load_mark() -> tuple[int, int] | None:
    path = _mark_path()
    if not os.path.isdir(os.path.dirname(path) or "."):
        mem = _SHELL_MEMORY_MARK
        return None if mem["ts"] is None else (int(mem["ts"]), int(mem["n"]))
    try:
        with open(path, "r", encoding="utf-8") as fh:
            obj = json.load(fh)
        return int(obj["ts"]), int(obj.get("n") or 0)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _save_mark(ts: int, n: int) -> None:
    path = _mark_path()
    if not os.path.isdir(os.path.dirname(path) or "."):
        _SHELL_MEMORY_MARK.update(ts=ts, n=n)
        return
    try:
        atomic_write.write_text(path, json.dumps({"ts": ts, "n": n}))
    except OSError:
        _SHELL_MEMORY_MARK.update(ts=ts, n=n)


def book_shell_rows(handlers, now: float | None = None) -> int:
    """Hand every shell row not booked yet to ``handlers``; how many.

    The mark is the newest booked row's second and how many rows share
    it, because `record` stamps whole seconds and two runs can finish in
    one — a mark of the second alone would skip the second of them.
    Kept on disk, so a restart books what landed while the panel was down
    rather than either booking everything again (a report per old
    failure, the usage ledger counted twice) or nothing. A first boot
    starts `SHELL_BACKLOG_S` back. A handler that raises costs that
    handler, never the pass or the mark.
    """
    now = time.time() if now is None else now
    mark = _load_mark()
    if mark is None:
        mark = (int(now - SHELL_BACKLOG_S), 0)
    mark_ts, mark_n = mark
    rows = [r for r in tail(SHELL_TAIL) if is_shell_row(r)]
    fresh: list[dict] = []
    at_mark = 0
    for row in rows:
        ts = int(row.get("ts") or 0)
        if ts < mark_ts:
            continue
        if ts == mark_ts:
            at_mark += 1
            if at_mark <= mark_n:
                continue
        fresh.append(row)
    if not fresh:
        if _load_mark() is None:
            # A first boot: pin the backlog window where it started, or
            # it slides forward a minute every tick until a row lands.
            _save_mark(mark_ts, mark_n)
        return 0
    # Every row in the newest booked second is booked now, whichever pass
    # booked it, so the mark is that second and all of them.
    last_ts = max(int(r.get("ts") or 0) for r in fresh)
    last_n = sum(1 for r in rows if int(r.get("ts") or 0) == last_ts)
    for row in fresh:
        for handler in handlers:
            try:
                handler(row)
            except Exception:  # noqa: BLE001 — one handler, never the pass
                logging.getLogger("brain.journal").debug(
                    "shell row handler %r raised", handler, exc_info=True)
    _save_mark(last_ts, last_n)
    return len(fresh)


def main(argv: list[str] | None = None) -> int:
    """``journal.py record --source S --exit N [...]`` — the shell half's
    one door. Always exits 0 and prints nothing: this is bookkeeping about
    a run, and it may never be the reason a pass reports a failure."""
    import argparse
    parser = argparse.ArgumentParser(prog="journal.py")
    sub = parser.add_subparsers(dest="cmd")
    rec = sub.add_parser("record")
    rec.add_argument("--source", required=True)
    rec.add_argument("--exit", type=int, default=0, dest="exit_code")
    rec.add_argument("--envelope", default="",
                     help="a file holding the run's JSON stdout")
    rec.add_argument("--stderr", default="", help="a file holding its stderr")
    rec.add_argument("--error", default="",
                     help="the caller's own failure verdict on a run that exited 0")
    rec.add_argument("--run-id", default="")
    rec.add_argument("--model", default="")
    rec.add_argument("--duration", type=float, default=None)
    rec.add_argument("--timeout-exit", type=int, default=124)
    rec.add_argument("--extra", action="append", default=[],
                     help="key=value, carried on the row")
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return 0
    if args.cmd != "record":
        return 0

    def _read(path: str, limit: int = 2_000_000) -> str:
        if not path:
            return ""
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                return fh.read(limit)
        except OSError:
            return ""

    extra: dict = {}
    for pair in args.extra:
        key, _, value = pair.partition("=")
        if key.strip():
            extra[key.strip()[:32]] = value[:120]
    try:
        record_shell(args.source, args.exit_code,
                     envelope=envelope_of(_read(args.envelope)),
                     stderr_text=_read(args.stderr, 200_000),
                     error=args.error.strip()[:MAX_ERROR],
                     run_id=args.run_id.strip(), model=args.model.strip(),
                     duration_s=args.duration, extra=extra,
                     timeout_exit=args.timeout_exit)
    except Exception:  # noqa: BLE001 — never the reason a pass fails
        pass
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
