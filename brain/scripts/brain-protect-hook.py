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
"""
from __future__ import annotations

import json
import os
import re
import sys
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
