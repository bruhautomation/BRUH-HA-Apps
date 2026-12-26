"""Whether a shell command writes brAIn's own app options.

The options hold what the household decided about brAIn itself: the off-limits
list, whether it asks before it acts, the terminal's password. A person
changes them, on brAIn's settings page or on the app's Configuration tab; a
command brAIn runs does not. `brain-action-gate.py` asks `writes` before every
Bash call, in every permission mode.

It covers a command that sets them directly, and it is a safeguard and not a
lock. The answer comes from the words of each command (`brain_shell.commands`): the
program, the address it is given and whether it sends anything there. Text that
mentions the address is not a write, and neither is reading. The panel and
run.sh save options from their own processes, which no hook stands before.
"""
from __future__ import annotations

import os
import posixpath
import re
import socket
from urllib.parse import unquote

import brain_shell

REFUSAL = ("brAIn's own app options are never changed by a command brAIn runs: "
           "a person changes them on brAIn's settings page (⚙) or on the "
           "app's Configuration tab in Home Assistant.")

ADDRESS_RE = re.compile(r"(?:^|/)(?:addons|apps)/([^/]+)/options")
OWN_RE = re.compile(r"(?:local|[0-9a-f]{8})_brain")
# Where the Supervisor answers, and where Core passes on to it.
HOSTS = frozenset({"", "supervisor", "hassio", "supervisor.local.hass.io",
                   "hassio.local.hass.io"})
SUPERVISOR_IP = socket.inet_aton("172.30.32.2")
THROUGH_CORE = "/api/hassio"
# The app's name for the Supervisor's `ha` command, before and after add-ons
# became apps, and in brAIn's own `ha`.
HA_GROUPS = frozenset({"addon", "addons", "add-on", "add-ons", "app", "apps"})
READS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})

CURL_SHORT = "AbcCdDeEFhHKmMoPQrtTuUwxXyYz"
CURL_LONG = frozenset({
    "--request", "--url", "--data", "--data-ascii", "--data-binary",
    "--data-raw", "--data-urlencode", "--json", "--form", "--form-string",
    "--upload-file", "--header", "--user", "--output", "--referer",
    "--user-agent", "--cookie", "--cookie-jar", "--write-out", "--proxy",
    "--max-time", "--connect-timeout", "--retry", "--config", "--url-query",
    "--resolve", "--oauth2-bearer", "--cacert", "--unix-socket"})
CURL_SENDS = ("--data", "--json", "--form", "--upload-file", "-d", "-F", "-T")
WGET_SHORT = "aeioOPtTUwQlADRXIB"
WGET_LONG = frozenset({
    "--method", "--post-data", "--post-file", "--body-data", "--body-file",
    "--header", "--output-document", "--output-file", "--user", "--password",
    "--user-agent", "--referer", "--timeout", "--tries"})
WGET_SENDS = ("--post-data", "--post-file")
HTTPIE_SHORT = "aAops"
HTTPIE_LONG = frozenset({
    "--auth", "--auth-type", "--output", "--print", "--style", "--pretty",
    "--session", "--timeout", "--proxy", "--raw", "--verify"})
HTTPIE_ITEM_RE = re.compile(r"[^:=@]+(?::=|=(?!=)|@)")
# What the `ha` command takes anywhere and that sets nothing.
HA_LONG = frozenset({"--api-token", "--config", "--endpoint", "--log-level"})
HA_QUIET = HA_LONG | {"--help", "-h", "--raw-json", "--no-progress"}


def own_slug(slug: str) -> bool:
    """Whether `slug` is this app. The Supervisor names an app's container
    after its slug, with dashes, so the app knows its own without asking."""
    slug = slug.replace("-", "_")
    host = (os.environ.get("BRAIN_ADDON_SLUG", "").strip()
            or socket.gethostname()).replace("-", "_")
    if slug in ("self", host):
        return True
    return not host.endswith("_brain") and bool(OWN_RE.fullmatch(slug))


def supervisor_host(host: str) -> bool:
    """Whether `host` is the Supervisor, or a variable nobody here can read."""
    host = host.rpartition("@")[2].partition(":")[0].lower().rstrip(".")
    try:
        return socket.inet_aton(host) == SUPERVISOR_IP
    except OSError:
        return host in HOSTS


def own_address(word: str) -> bool:
    address = re.sub(r"^\w+://", "", unquote(re.split(r"[?#]", word)[0]))
    address = posixpath.normpath(address) if address else ""
    found = ADDRESS_RE.search(address)
    if not found or address[found.end():] or not own_slug(found[1]):
        return False
    before = address[:found.start()]
    host = before.partition("/")[0]
    return ("$" in host or before.endswith(THROUGH_CORE)
            or supervisor_host(host))


def _given(args: list[str], short: str, long: frozenset) -> list[tuple[str, str]]:
    """`(flag, value)` for each flag and `("", word)` for every other word.
    `short` and `long` are the flags that take the next word."""
    out, args = [], args[::-1]
    while args:
        word = args.pop()
        if word == "--":
            return out + [("", w) for w in reversed(args)]
        if word.startswith("--"):
            name, joined, value = word.partition("=")
            if not joined and name in long and args:
                value = args.pop()
            out.append((name, value))
        elif word.startswith("-") and len(word) > 1:
            for n, letter in enumerate(word[1:], 2):
                if letter in short:
                    out.append((f"-{letter}", word[n:] or (args.pop() if args else "")))
                    break
                out.append((f"-{letter}", ""))
        else:
            out.append(("", word))
    return out


def _sends(method: str, data: bool) -> bool:
    return method.upper() not in READS if method else data


def _curl(args: list[str]) -> bool:
    # `--next` starts another request on the same line.
    cuts = [n for n, w in enumerate(args) if w in ("--next", "-:")]
    for start, cut in zip([0] + [n + 1 for n in cuts], cuts + [len(args)], strict=True):
        given = _given(args[start:cut], CURL_SHORT, CURL_LONG)
        flags = {name for name, _ in given}
        method = [v for k, v in given if k in ("-X", "--request")][-1:]
        data = (any(f.startswith(CURL_SENDS) for f in flags)
                and not flags & {"-G", "--get", "-I", "--head"})
        if _sends("".join(method), data) and any(
                own_address(v) for k, v in given if k in ("", "--url")):
            return True
    return False


def _wget(args: list[str]) -> bool:
    given = _given(args, WGET_SHORT, WGET_LONG)
    method = [v for k, v in given if k == "--method"][-1:]
    data = any(k in WGET_SENDS for k, _ in given)
    return _sends("".join(method), data) and any(
        own_address(v) for k, v in given if not k)


def _httpie(args: list[str]) -> bool:
    given = _given(args, HTTPIE_SHORT, HTTPIE_LONG)
    words = [v for k, v in given if not k]
    method = words.pop(0) if words and words[0].isalpha() and len(words) > 1 else ""
    data = (any(k == "--raw" for k, _ in given)
            or any(HTTPIE_ITEM_RE.match(w) for w in words[1:]))
    return _sends(method, data) and own_address("".join(words[:1]))


def _ha(args: list[str]) -> bool:
    """`ha apps options <slug>` alone shows them; anything beside it sets."""
    given = _given(args, "", HA_LONG)
    words = [v for k, v in given if not k]
    return (len(words) > 2 and words[0] in HA_GROUPS and words[1] == "options"
            and own_slug(words[2])
            and (len(words) > 3 or any(k and k not in HA_QUIET for k, _ in given)))


def _bashio_option(args: list[str]) -> bool:
    return bool(args) and own_slug(args[2] if len(args) > 2 else "self")


def _bashio_api(args: list[str]) -> bool:
    return len(args) > 1 and _sends(args[0], False) and own_address(args[1])


PROGRAMS = {
    "curl": _curl, "wget": _wget,
    "http": _httpie, "https": _httpie, "xh": _httpie, "xhs": _httpie,
    "ha": _ha, "hass": _ha,
    "ha-addon": lambda args: _ha(["addon", *args]),
    "ha-addon.sh": lambda args: _ha(["addon", *args]),
    "bashio::addon.option": _bashio_option, "bashio::app.option": _bashio_option,
    "bashio::api.supervisor": _bashio_api,
}


# What every write that names this app has in its text: which program, and which
# app (bashio's own function means this one when it names none).
PROGRAM_RE = re.compile(rf"(?<![\w-])(?:{'|'.join(map(re.escape, PROGRAMS))})(?![\w-])")
OWN_NAME_RE = re.compile(r"self|brain|::a(?:ddon|pp)\.option")


def may_write(text: str) -> bool:
    return ("option" in text and bool(OWN_NAME_RE.search(text))
            and bool(PROGRAM_RE.search(text)))


def writes(command: str) -> bool:
    """Whether this command line plainly writes brAIn's own options."""
    if "option" not in re.sub(r"[\\'\"\n]", "", command):
        return False
    programs = frozenset(PROGRAMS)
    too_much = (brain_shell.TooMuch, RecursionError)
    try:
        ran = brain_shell.commands(command, programs)
    except too_much:
        try:
            ran = brain_shell.named(command, programs, may_write)
        except too_much:
            return True
    return any(words[0] in PROGRAMS and PROGRAMS[words[0]](words[1:])
               for words in ran)
