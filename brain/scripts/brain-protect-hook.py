#!/usr/bin/env python3
"""PreToolUse hook: `protected_entities` on the routes around the MCP server,
and the files that hold passwords and keys.

`protected_entities` is enforced at one chokepoint — `call_service` in the
MCP server — and every Claude path that reaches the house through a TOOL
meets it there. Two routes never touch a tool. A shell can call a service
directly (`ha service call …`, which is `ha-service.sh` curling Core with
the Supervisor token, `ha entity set …`, or a curl of its own), and an edit can write an
automation or a script that acts on the entity the next time it runs. Both
were open in the terminal, the chat and a Fix it run, and DOCS.md said so.

So this hook stands where those two routes start:

- **A shell service call is refused whenever the list is non-empty.** A
  command line cannot be resolved to the entities it reaches — a `--data`
  payload, an area, a device, a template, a variable — and "I could not
  tell" may not be read as "nothing is protected", which is the MCP
  server's own rule for a label or a floor. The refusal names the route
  that can tell: the `call_service` tool. Reading (`ha service list`, a GET
  of the service list) is not a call and is left alone.
- **A YAML edit that names a protected entity is refused.** Write's new
  content, Edit's replacement, every MultiEdit replacement: if one of them
  names an entity the list covers, the edit does not happen. That includes
  context an Edit merely carries along, deliberately — changing an
  automation that already unlocks the door changes how the door is
  unlocked, and a person can still make that edit by hand.

What it cannot see is said rather than hidden: a shell command that edits
a file (`sed -i`, a heredoc), or a service called from a script nobody
named. Those are a person's own terminal, and the list is a guard on what
brAIn does on its own, not a sandbox.

**The files that hold passwords and keys are not read or written**
(`kept_file`), whatever the protected list says: any `secrets.yaml`, Home
Assistant's `.storage` and `.cloud`, and where brAIn keeps its own keys. The
rule used to be a sentence in the generated CLAUDE.md, which a voice agent
never loads and nothing enforced. Read, the edit tools and the search tools
name their file, so there it is exact. A shell command is read for the paths
it names, each resolved from the folder it stands in, and a pattern that
leaves a file out is not naming it; a wildcard or a recursive search that
happens to pass one is not seen.

Parsed exactly as `ha_mcp_server` and `automation_writer` parse the option
(comma-separated; an exact id, `domain.*` or `*`), because a second reading
of the same option is a second answer to "is this protected".

A hook that refuses prints Claude Code's PreToolUse decision on stdout and
exits 0; one that allows prints nothing. Anything it cannot read allows:
a hook that crashed on a malformed payload would cost the edit, and an
empty list is the answer "nothing is protected" honestly.

It does one more thing, and only for a command it allows, because it is
the one hook that already reads every Bash command before it runs: the
files that command names under /config (and the other trees brAIn hands
over) are handed to the claude user first when it cannot write them
(`brain_own.ensure_writable_command`). The Edit tool writes a new file and
renames it, which the claude user's own /config lets it do; a shell
redirect, a `tee` or Python's `open(path, "w")` writes in place, into a
file Home Assistant's editor last saved as root. That step fails open: a
panel that is down or slow costs at most a few seconds and never the
command, and a refused command asks nothing.

And a service call it allows is put on the action ledger (`note_calls`), so
History lists what a shell did beside what a tool did: the service and the
entity ids it names, never the command itself, which can hold anything. That
line is written before a person may be asked, so the same hook runs after the
command too and says how it ended (`note_ended`); a line that never gets that
one was refused or cut short.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

YAML_SUFFIXES = (".yaml", ".yml")

# A service CALL from a shell: the `ha` dispatcher and `ha-service`, and the
# REST route itself wherever it is reached from (curl, wget, a python
# one-liner). `/api/services/<domain>/<service>` is a call; the bare list
# is a read.
SHELL_CALL_RES = (
    re.compile(r"\bha(?:-|\s+)service(?:\.sh)?\s+call\b"),
    re.compile(r"\bha(?:-|\s+)entity(?:\.sh)?\s+set\b"),
    re.compile(r"/api/services/[A-Za-z0-9_]+/[A-Za-z0-9_]+"),
    # Core's WebSocket call, from a script written into the command line.
    re.compile(r"call_service[\s\S]*(?:/api/websocket|/core/websocket)"
               r"|(?:/api/websocket|/core/websocket)[\s\S]*call_service"),
)

# The same calls, read for the service they name; `ha entity set` works its
# own out of the entity and the state (`ha-entity.sh`, cmd_set).
SERVICE_RE = re.compile(
    r"\bha(?:-|\s+)service(?:\.sh)?\s+call\s+['\"]?([a-z0-9_]+)\.([a-z0-9_]+)"
    r"|/api/services/([a-z0-9_]+)/([a-z0-9_]+)", re.I)
SET_RE = re.compile(r"\bha(?:-|\s+)entity(?:\.sh)?\s+set\s+['\"]?"
                    r"(([a-z0-9_]+)\.[a-z0-9_]+)['\"]?\s+['\"]?([^\s'\"]+)", re.I)
SOCKET_RES = tuple(re.compile(
    rf"['\"]?\b{key}\b\\*['\"]?\s*[:=]\s*\\*['\"]([a-z0-9_]+)", re.I)
    for key in ("domain", "service"))
# What follows `entity_id` up to the end of its value: one id or a list.
ENTITY_VALUE_RE = re.compile(
    r"\bentity_id\b[\\'\"\s]*[:=]\s*(\[[^\]]*\]|[\\'\"]*[^\s'\"\\}]+)", re.I)
# A search for a call makes none.
SEARCH_RE = re.compile(r"\s*(?:\S*/)?(?:[efz]?grep|rg|ag)\s")
# One command of a line: quoted text is never split.
PART_RE = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"|\\.|(&&|\|\||[;\n|&])|.", re.S)
MAX_CALLS = 20
LEDGER_FILE = os.environ.get("BRAIN_ACTION_LEDGER",
                             "/config/.brain/actions.jsonl")

# The folders and files `kept_file` answers for. `panel/ownership.py` refuses
# to hand the same ones under the config folder over.
CONFIG_DIR = os.environ.get("BRAIN_CONFIG_DIR", "/config")
KEPT = tuple(os.path.join(CONFIG_DIR, *parts) for parts in (
    (".storage",), (".cloud",), (".brain", "secrets"))) + (
    "/data/options.json", "/data/.brain_env")
KEPT_NAME = "secrets.yaml"

# What a shell word can end at, and what joins a path to something else in
# one (`if=/x`, `HEAD:x`, `@x`).
WORD_RE = re.compile(r"[^\s'\"`;|&<>(){}$]+")
JOIN_RE = re.compile(r"[=:,@]")
# A name a search or a copy is told to leave out.
LEFT_OUT_RE = re.compile(
    r"(?:(?:!|-not)\s+-i?(?:name|path)|--exclude(?:-dir)?)[\s=]+\S+"
    r"|-i?(?:name|path)\s+\S+\s+-prune\b")
CD_RE = re.compile(r"(?:\b(?:cd|pushd)|(?<!\S)-C)\s+['\"]?([^\s'\";|&)]+)")

ENTITY_RE = re.compile(r"(?<![\w.])([a-z_][a-z0-9_]*)\.([a-z0-9_]+)(?![\w])")


def patterns() -> list[str]:
    raw = os.environ.get("BRAIN_PROTECTED_ENTITIES", "")
    return [p.strip().lower() for p in raw.split(",") if p.strip()]


def named_protected(text: str, pats: list[str]) -> list[str]:
    """The protected entity ids `text` names, in the order it names them."""
    found: list[str] = []
    for match in ENTITY_RE.finditer((text or "").lower()):
        entity = f"{match.group(1)}.{match.group(2)}"
        domain = match.group(1)
        if any(p in (entity, f"{domain}.*", "*") for p in pats):
            if entity not in found:
                found.append(entity)
    return found


def is_morph_dashboard(path: str) -> bool:
    """Morph's dashboard file, which SHOWS entities and acts on none.

    A dashboard names nearly every entity in a house, the locks among them,
    so refusing any YAML that names a protected one refused every whole-file
    rewrite brAIn made of it: a Tell from Morph read "Editing dashboard.yaml"
    and the dashboard never changed (house report). A card on it does
    nothing until a person presses it, which is the person acting. Compared
    on real paths, so a link named dashboard.yaml that leads to
    automations.yaml is still checked."""
    target = os.environ.get("BRAIN_MORPH_DASHBOARD", "/config/morph/dashboard.yaml")
    try:
        return os.path.realpath(path) == os.path.realpath(target)
    except (OSError, ValueError):
        return False


def is_shell_call(command: str) -> bool:
    return any(rx.search(command or "") for rx in SHELL_CALL_RES)


def _parts(command: str) -> list[str]:
    """The commands of one line, split where the shell would split them."""
    parts = [""]
    for match in PART_RE.finditer(command):
        if match.group(1):
            parts.append("")
        else:
            parts[-1] += match.group(0)
    return parts


def _ids(text: str) -> list[str]:
    """The entity ids given as an `entity_id` in `text`."""
    found = []
    for value in ENTITY_VALUE_RE.findall(text):
        found += [f"{m.group(1)}.{m.group(2)}"
                  for m in ENTITY_RE.finditer(value.lower())]
    return list(dict.fromkeys(found))[:50]


def shell_calls(command: str) -> list[tuple[str, str, list[str]]]:
    """`(domain, service, entity ids)` for each service call a command makes,
    as far as its text says: a variable or a file it reads is not followed,
    and a call that hides behind one is a call with nothing named."""
    if not is_shell_call(command):
        return []
    parts = _parts(command)
    kept = [part for part in parts if not SEARCH_RE.match(part)]
    if len(kept) < len(parts):
        command = "\n".join(kept)
        if not is_shell_call(command):
            return []
    out = []
    for part in kept:
        for match in SERVICE_RE.finditer(part):
            domain, service = (g.lower() for g in match.groups() if g)
            out.append((domain, service, _ids(part)))
        for match in SET_RE.finditer(part):
            entity, domain, state = (g.lower() for g in match.groups())
            service = ("set_value" if domain in ("input_number", "number",
                                                 "input_text", "text") else
                       "select_option" if domain in ("input_select", "select")
                       else f"turn_{state}" if state in ("on", "off") else "")
            if service:
                out.append((domain, service, [entity]))
    if not out and SHELL_CALL_RES[-1].search(command):
        # Written into a script: its one message, whole.
        said = [rx.findall(command) for rx in SOCKET_RES]
        out = [(d.lower(), s.lower(), _ids(command) if len(said[0]) == 1 else [])
               for d, s in zip(*said, strict=False)]
    return out[:MAX_CALLS] or [("", "", [])]


def _ledger():
    """`brain_ledger.py`, which sits beside this file."""
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.append(here)
    import brain_ledger
    return brain_ledger


def _calls_of(payload: dict) -> tuple[str, list]:
    if str(payload.get("tool_name") or "") != "Bash":
        return "", []
    command = str((payload.get("tool_input") or {}).get("command") or "")
    return command, shell_calls(command)


def note_calls(payload: dict) -> None:
    """Put an allowed command's service calls on the action ledger. Never
    raises: a line that cannot be written costs History that line."""
    try:
        _command, calls = _calls_of(payload)
        if not calls:
            return
        ledger = _ledger()
        channel = re.sub(r"[^a-z0-9_-]", "", os.environ.get(
            "BRAIN_CHANNEL", "").strip().lower())[:32]
        if not channel and (os.environ.get("BRAIN_ASSIST_ACCESS")
                            or "BRAIN_EXPOSED_ONLY" in os.environ):
            channel = "voice"
        said = {"via": "shell", "channel": channel,
                "run_id": _word(payload.get("session_id")),
                "call": _word(payload.get("tool_use_id"))}
        now = time.time()
        for n, (domain, service, entities) in enumerate(calls):
            if not ledger.only_reads(domain, service):
                ledger.append(LEDGER_FILE, {
                    "ts": now + n / 1000, "domain": domain,
                    "service": service, "entities": entities,
                    **{k: v for k, v in said.items() if v}})
    except Exception:  # noqa: BLE001 — a hook may not cost the call over a bug
        pass


def _word(value) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", str(value or ""))[:64]


def _says_how(command: str, calls: list, tool_input: dict) -> bool:
    """Whether the command's own ending is the call's. brAIn's `ha` commands
    end with an error when Home Assistant refused; a curl does not, and a
    line of several commands ends as its last one did."""
    return (len(calls) == 1 and bool(calls[0][0])
            and len(_parts(command.strip())) == 1
            and "/api/" not in command and "/websocket" not in command
            and "$(" not in command and "`" not in command
            and not tool_input.get("run_in_background"))


def note_ended(payload: dict, failed: bool) -> None:
    """Say on the ledger how the calls of a command that has run ended:
    ``ok`` or ``failed`` where the command says so (`_says_how`), else
    ``ran``. Never raises."""
    try:
        command, calls = _calls_of(payload)
        call = _word(payload.get("tool_use_id"))
        if not calls or not call:
            return
        how = {"outcome": "ran"}
        if _says_how(command, calls, payload["tool_input"]):
            how = {"outcome": "failed", "why": "the command ended with an "
                   "error"} if failed else {"outcome": "ok"}
        with open(LEDGER_FILE, "rb") as fh:
            fh.seek(max(0, fh.seek(0, os.SEEK_END) - 262144))
            lines = fh.read().decode("utf-8", "replace").splitlines()
        for line in lines:
            row = json.loads(line) if f'"{call}"' in line else {}
            if row.get("call") == call:
                _ledger().append(LEDGER_FILE, {"ts": time.time(),
                                               "of": row["ts"], **how})
    except Exception:  # noqa: BLE001 — as above
        pass


def kept_file(path: str, folder: str) -> str:
    """The file or folder this rule keeps shut that `path` is or is in, as a
    person would name it, or "". `folder` is where a relative path starts;
    a link is followed."""
    full = os.path.normpath(os.path.join(folder, path))
    try:
        real = os.path.realpath(full)
    except ValueError:      # no path at all: a null byte in it
        return ""
    for target in (full, real):
        if os.path.basename(target) == KEPT_NAME:
            return target
        for kept in KEPT:
            if target == kept or target.startswith(kept + os.sep):
                return kept
    return ""


def shell_kept_file(command: str, folder: str) -> str:
    """The first such file a shell command names, or ""."""
    command = LEFT_OUT_RE.sub(" ", command)
    folders = [folder]
    for match in CD_RE.finditer(command):
        folders.append(os.path.join(folders[-1], match.group(1)))
    folders = list(dict.fromkeys(folders))
    for word in dict.fromkeys(WORD_RE.findall(command)):
        if word.startswith("-"):
            word = word[word.find("/"):] if "/" in word else ""
        for piece in JOIN_RE.split(word):
            for start in folders if piece else ():
                found = kept_file(piece, start)
                if found:
                    return found
    return ""


def kept_refusal(tool: str, tool_input: dict, folder: str) -> str | None:
    """Why this call may not have its file, or None."""
    if tool == "Bash":
        found = shell_kept_file(str(tool_input.get("command") or ""), folder)
    else:
        keys = ["file_path", "notebook_path", "path", "glob"]
        if tool == "Glob":
            keys.append("pattern")
        found = next(filter(None, (
            kept_file(str(tool_input[k]), folder)
            for k in keys if tool_input.get(k))), "")
    if not found:
        return None
    reason = (f"brAIn never reads or changes {found}: passwords and keys are "
              "kept there. That is a rule of brAIn's, not a file permission, "
              "so do not look for another way in. Say that brAIn does not "
              "open it, or ask the Home Assistant tools for what you need.")
    if tool == "Bash":
        reason += (" If the command only passes over it, leave it out "
                   "(--exclude=…, ! -name …).")
    return reason


def edited_text(tool: str, tool_input: dict) -> str:
    """What an edit would put into the file."""
    if tool == "Write":
        return str(tool_input.get("content") or "")
    if tool == "Edit":
        return str(tool_input.get("new_string") or "")
    if tool == "MultiEdit":
        edits = tool_input.get("edits")
        if isinstance(edits, list):
            return "\n".join(str(e.get("new_string") or "")
                             for e in edits if isinstance(e, dict))
    return ""


def decide(payload: dict, pats: list[str]) -> str | None:
    """The refusal sentence for this tool call, or None to allow it."""
    if not isinstance(payload, dict):
        return None
    tool = str(payload.get("tool_name") or "")
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    kept = kept_refusal(tool, tool_input,
                        str(payload.get("cwd") or CONFIG_DIR))
    if kept or not pats:
        return kept
    if tool == "Bash":
        command = str(tool_input.get("command") or "")
        if is_shell_call(command):
            return ("protected_entities is set, and a service called from a shell "
                    "cannot be checked against it — its target can be a data "
                    "payload, an area, a device or a template. Call the service "
                    "with the Home Assistant call_service tool instead, which "
                    "checks the target and refuses only a protected one.")
        return None
    if tool in ("Write", "Edit", "MultiEdit"):
        path = str(tool_input.get("file_path") or "")
        if not path.lower().endswith(YAML_SUFFIXES):
            return None
        if is_morph_dashboard(path):
            return None
        hits = named_protected(edited_text(tool, tool_input), pats)
        if hits:
            names = ", ".join(hits[:5]) + (" …" if len(hits) > 5 else "")
            return (f"This edit names {names}, which protected_entities covers. "
                    "brAIn does not write automations, scripts or other YAML "
                    "that reach a protected entity; make this change by hand "
                    "in Home Assistant, or take the entity off the list first.")
    return None


def make_writable(payload) -> None:
    """Hand the files an allowed Bash command names to the claude user when
    it cannot write them. Never raises; a missing `brain_own.py` is a step
    skipped."""
    try:
        if str(payload.get("tool_name") or "") != "Bash":
            return
        tool_input = payload.get("tool_input")
        if not isinstance(tool_input, dict):
            return
        here = str(Path(__file__).resolve().parent)
        if here not in sys.path:
            sys.path.append(here)
        import brain_own
        brain_own.ensure_writable_command(str(tool_input.get("command") or ""))
    except Exception:  # noqa: BLE001 — a hook may not cost the call over a bug
        pass


# YOLO mode: the owner's opt-in to no restrictions. The panel writes "on"
# here; this file is spelled the same in the panel and the MCP server.
YOLO_FILE = os.environ.get("BRAIN_YOLO_FILE", "/data/brain-yolo")


def yolo_mode() -> bool:
    try:
        with open(YOLO_FILE, "r", encoding="utf-8") as fh:
            return fh.read().strip() == "on"
    except OSError:
        return False


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    event = payload.get("hook_event_name") if isinstance(payload, dict) else ""
    if event in ("PostToolUse", "PostToolUseFailure"):
        note_ended(payload, event == "PostToolUseFailure")
        return 0
    try:
        reason = None if yolo_mode() else decide(payload, patterns())
    except Exception:  # noqa: BLE001 — a hook may not cost the call over a bug
        reason = None
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}))
        return 0
    if isinstance(payload, dict):
        make_writable(payload)
        note_calls(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
