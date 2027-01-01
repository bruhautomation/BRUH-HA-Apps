#!/usr/bin/env python3
"""PreToolUse hook: ask brAIn's action gate before an acting tool runs.

Wired in run.sh's settings beside `brain-edit-snapshot.py`. Claude Code
hands every PreToolUse hook the tool name, its input, the session id and
the transcript path on stdin; this posts the call to the panel's
`/api/gate` over loopback and turns the answer into the hook's own output.

Five rules, each a test (`tests/test_action_gate.py`).

**It never says allow.** A PreToolUse `allow` bypasses Claude Code's own
permission system — the chat's Discuss ask rules, every deny rule, the
prompt a terminal would have shown. So an allowed call is this script
printing NOTHING and exiting 0, which leaves every other rule exactly where
it was. It can only ever add a refusal or a question.

**Unreachable is never allow.** A panel that does not answer, answers late,
or answers something unreadable: a run somebody is watching (`chat`,
`terminal`) is asked; any other run is refused. Fail closed where nobody can
be asked, fail to a question where somebody can.

**Only acting tools are sent**, and the list is a copy of
`consequence.GATED_MCP` held equal to it by a test, because this has to
answer without the panel — a read costs nothing but the Python start.
Built-in file and shell tools are sent only under a change contract.

**A voice agent at the voice level is not sent at all.** It runs under the
narrowest deterministic floors the add-on has — exposed entities only, an
allow-list of services — and a voice command waiting on a loopback round
trip and a model is a voice command that times out. A wider voice agent is
gated like anything else.

**The person's words are read from the transcript and nothing else is.**
Their own turns only: a `tool_result` block, a system reminder, a command's
output and the assistant's text are all excluded, because those are where
text somebody else wrote arrives.

**Spending money is always asked** (`ALWAYS_ASK`): a person approves every
purchase with the cart in front of them, in every mode, YOLO included, and
where nobody can be asked it is refused.

**A command never writes brAIn's own app options** (`own_options`): refused
here in every mode, YOLO included, because what they hold (the off-limits
list, whether brAIn asks) is the household's answer about brAIn. The panel is
told only so that it counts the refusal with its others.

Every path exits 0 with a JSON decision or nothing; a crash here must not
wedge every acting tool, so an exception is treated as unreachable.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

PANEL_URL = os.environ.get("BRAIN_PANEL_URL", "http://127.0.0.1:8099")
TIMEOUT_S = float(os.environ.get("BRAIN_GATE_TIMEOUT_S", "25"))
MCP_PREFIX = "mcp__home-assistant__"
INTERACTIVE = frozenset({"chat", "terminal"})
# A copy of `consequence.GATED_MCP`; `tests/test_action_gate.py` holds the
# two equal.
GATED_MCP = frozenset({
    "call_service", "control_light", "control_climate",
    "control_media_player", "control_cover", "control_fan", "control_switch",
    "control_lock", "control_alarm", "control_vacuum", "activate_scene",
    "run_script", "reload_config", "fire_event", "remember_fact",
    "bright_show", "print_label", "minecraft_addons", "minecraft_command",
    "minecraft_player", "minecraft_server", "minecraft_teleport",
    "minecraft_world", "minecraft_job", "music_assistant_command",
    "music_assistant_play",
    "music_assistant_player", "music_assistant_remove_players",
    "esphome_clean", "esphome_compile", "esphome_create_device",
    "esphome_delete_device", "esphome_install", "esphome_set_secret",
    "esphome_update_firmware", "esphome_write_config",
    "set_device_class", "show_switch_as", "stop_showing_switch_as",
    "set_sensor_display",
    "bambu_print", "bambu_control", "bambu_slice", "bambu_design",
    "garden_log_harvest", "garden_log_spray", "garden_queue_spray",
    "garden_adjust_inventory", "garden_add_crop", "garden_log_note",
    "cooking_control",
    "twinkly_control", "twinkly_design", "cast_show", "cast_setup",
    "cast_layout", "boxes_edit", "photos_edit", "igor_set", "igor_panel_save",
    "igor_look_save", "igor_undo",
    "calendar_add", "todo_edit",
    "browser_task", "browser_answer", "browser_stop", "browser_purchase",
    "report_bug", "timed_action", "note_personality_change",
    "set_assistant_exposure", "edit_dashboard",
})
# Tools a person is ALWAYS asked about, whatever the switch, the gate's
# model, YOLO mode or the person's words say: spending the household's money
# (BRUH Browser placing an order). Decided here, without the panel, so it
# holds when the panel is down: `ask` where somebody is watching (the chat's
# approval card, the terminal's prompt, both showing the cart and total the
# call carries), `deny` everywhere else. The one rule YOLO does not lift.
ALWAYS_ASK = frozenset({"browser_purchase"})
# A gated tool's actions that only read: asking which add-ons exist,
# searching Modrinth or asking how a designed part is doing changes nothing, and a gate in front of a search is a
# model call per question.
READ_ONLY_ACTIONS = {"minecraft_addons": frozenset({"list", "search"}),
                     "bambu_design": frozenset({"status"}),
                     "cast_layout": frozenset({"get", "try"}),
                     "timed_action": frozenset({"list"})}
CONTRACT_BUILTINS = frozenset({"Bash", "Write", "Edit", "MultiEdit",
                               "NotebookEdit"})
TAIL_BYTES = 256 * 1024
MAX_WORDS = 6
MAX_WORD_CHARS = 1200
# Text a harness puts in a user turn that is not the person typing.
NOT_THE_PERSON = ("<system-reminder", "<command-", "<local-command",
                  "<task-notification",
                  "Caveat: The messages below", "[Request interrupted")


def channel() -> str:
    word = os.environ.get("BRAIN_CHANNEL", "").strip().lower()
    return "".join(ch for ch in word if ch.isalnum() or ch == "_")[:32]


def voice_level() -> bool:
    return (os.environ.get("BRAIN_EXPOSED_ONLY", "") == "1"
            or os.environ.get("BRAIN_ASSIST_ACCESS", "").strip() == "voice")


def contract() -> dict | None:
    raw = os.environ.get("BRAIN_CHANGE_CONTRACT", "").strip()
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except ValueError:
        return {"invalid": True}
    return value if isinstance(value, dict) else {"invalid": True}


def gated(tool: str, under_contract: bool) -> bool:
    if tool.startswith(MCP_PREFIX):
        return tool[len(MCP_PREFIX):] in GATED_MCP
    return under_contract and tool in CONTRACT_BUILTINS


def reads_only(tool: str, tool_input) -> bool:
    name = tool[len(MCP_PREFIX):] if tool.startswith(MCP_PREFIX) else ""
    actions = READ_ONLY_ACTIONS.get(name)
    if not actions or not isinstance(tool_input, dict):
        return False
    return str(tool_input.get("action") or "").strip().lower() in actions


def task_words() -> list[str]:
    """What the person asked a task for, carried beside its prompt.

    A caller that wraps a request in its own prompt (Morph's Tell) hands
    the automation listener the person's words separately, and it exports
    them here, so the gate judges the change by what was asked rather than
    by the instructions the caller wrapped round it. Exported empty, it says
    nobody asked in words, and the prompt is not read for any (`main`).
    """
    text = os.environ.get("BRAIN_PERSON_WORDS", "").strip()
    return [text[:MAX_WORD_CHARS]] if text else []


def speaker(chan: str) -> dict | None:
    """The player and person a `minecraft_trusted` task was asked by."""
    if chan != "minecraft_trusted":
        return None
    return {"player": os.environ.get("BRAIN_MINECRAFT_PLAYER", "")[:17],
            "person": os.environ.get("BRAIN_MINECRAFT_PERSON", "")[:40]}


def _texts(content) -> list[str]:
    """The person's own text in one user message's content."""
    if isinstance(content, str):
        return [content]
    out = []
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                out.append(str(block.get("text") or ""))
            # tool_result, image and anything else are not the person.
    return out


def person_words(path: str) -> list[str]:
    """The person's last few turns, oldest first. [] when unreadable."""
    if not path or not path.endswith(".jsonl"):
        return []
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - TAIL_BYTES))
            raw = fh.read().decode("utf-8", "replace")
    except OSError:
        return []
    words: list[str] = []
    for line in raw.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict) or row.get("type") != "user":
            continue
        if row.get("isMeta") or row.get("isCompactSummary") \
                or row.get("toolUseResult") is not None:
            continue
        # A sub-agent's own rows, and what the CLI writes itself when a
        # background task ends: its report carries whatever that task read.
        origin = row.get("origin")
        if row.get("isSidechain") or (isinstance(origin, dict) and
                                      origin.get("kind") not in (None, "human")):
            continue
        message = row.get("message") if isinstance(row.get("message"), dict) \
            else {}
        if message.get("role") not in (None, "user"):
            continue
        for text in _texts(message.get("content")):
            text = text.strip()
            if not text or text.startswith(NOT_THE_PERSON):
                continue
            words.append(text[:MAX_WORD_CHARS])
    return words[-MAX_WORDS:]


def emit(decision: str, reason: str, chan: str) -> int:
    """Print the hook's answer. `allow` prints nothing, on purpose."""
    if decision == "ask" and chan not in INTERACTIVE:
        decision = "deny"
    if decision not in ("ask", "deny"):
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": f"brAIn's action gate: {reason}"[:500],
    }}))
    return 0


def unreachable(chan: str, why: str) -> int:
    if chan in INTERACTIVE:
        return emit("ask", f"it could not be reached ({why}), so you are "
                           "being asked instead", chan)
    return emit("deny", f"it could not be reached ({why}), and with nobody "
                        "here to ask, the action is refused", chan)


# YOLO mode: the owner's opt-in to no restrictions. The panel writes "on"
# here; this file is spelled the same in the panel and the MCP server.
YOLO_FILE = os.environ.get("BRAIN_YOLO_FILE", "/data/brain-yolo")


def yolo_mode() -> bool:
    try:
        with open(YOLO_FILE, "r", encoding="utf-8") as fh:
            return fh.read().strip() == "on"
    except OSError:
        return False


def always_ask(tool: str) -> bool:
    return tool.startswith(MCP_PREFIX) and tool[len(MCP_PREFIX):] in ALWAYS_ASK


def own_options(tool: str, tool_input) -> str:
    """The refusal for a shell command that writes brAIn's own app options
    (`brain_own_options.py`, beside this file), or ""."""
    if tool != "Bash" or not isinstance(tool_input, dict):
        return ""
    try:
        here = os.path.dirname(os.path.realpath(__file__))
        if here not in sys.path:
            sys.path.append(here)
        import brain_own_options
        return (brain_own_options.REFUSAL if brain_own_options.writes(
            str(tool_input.get("command") or "")) else "")
    except Exception:  # noqa: BLE001 — a bug here may not cost every command
        return ""


def ask_panel(body: dict, timeout: float) -> object:
    req = urllib.request.Request(
        f"{PANEL_URL}/api/gate", data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read(65536).decode("utf-8", "replace"))


def note_refused(chan: str) -> None:
    """Have the panel count a refusal decided here. Never the command, which
    can hold a token; and the refusal stands whatever the panel says."""
    try:
        ask_panel({"tool": "Bash", "channel": chan, "refused": "own_options"},
                  min(TIMEOUT_S, 2))
    except Exception:  # noqa: BLE001 — a count, not the decision
        pass


def main(stdin=None) -> int:
    chan = channel()
    try:
        payload = json.load(stdin or sys.stdin)
    except (ValueError, OSError):
        return 0      # not a payload this hook understands; nothing to gate
    if not isinstance(payload, dict):
        return 0
    tool = str(payload.get("tool_name") or "")
    if always_ask(tool):
        return emit("ask", "buying something always needs a person's yes — check "
                           "the store, items and total in this request before "
                           "you approve", chan)
    refusal = own_options(tool, payload.get("tool_input"))
    if refusal:
        note_refused(chan)
        return emit("deny", refusal, chan)
    if yolo_mode():
        return 0      # YOLO mode: nothing else is gated
    agreed = contract()
    if not gated(tool, agreed is not None):
        return 0
    if reads_only(tool, payload.get("tool_input")):
        return 0
    if voice_level() and chan == "voice":
        return 0
    try:
        answer = ask_panel({
            "tool": tool,
            "input": payload.get("tool_input") if isinstance(
                payload.get("tool_input"), dict) else {},
            "channel": chan,
            "session_id": str(payload.get("session_id") or "")[:64],
            "words": task_words() if "BRAIN_PERSON_WORDS" in os.environ
            else person_words(str(payload.get("transcript_path") or "")),
            "contract": agreed,
            "intervention": os.environ.get("BRAIN_INTERVENTION_ID", "")[:64],
            "exposed_only": os.environ.get("BRAIN_EXPOSED_ONLY", "") == "1",
            # Who asked, for a trusted grown-up's request from Minecraft's
            # chat: a house change held for approval is answered back to
            # them in the game. Set by the automation listener, never by a
            # run.
            "speaker": speaker(chan),
        }, TIMEOUT_S)
    except (urllib.error.URLError, OSError, ValueError, TimeoutError) as exc:
        return unreachable(chan, type(exc).__name__)
    except Exception as exc:  # noqa: BLE001 — a crash is unreachable, never allow
        return unreachable(chan, type(exc).__name__)
    if not isinstance(answer, dict) or answer.get("decision") not in (
            "allow", "ask", "deny"):
        return unreachable(chan, "an answer it could not read")
    return emit(answer["decision"], str(answer.get("reason") or ""), chan)


if __name__ == "__main__":
    sys.exit(main())
