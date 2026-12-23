"""A house change a trusted grown-up asked for in Minecraft, waiting for a person.

A grown-up whose row in ⚙ › Minecraft has "Can ask for anything" on (and
whose name the server checked) gets brAIn's chat from the game: the
`minecraft_trusted` task scope on its own channel. With "Let brAIn act
without asking" on, a house change simply happens, as in the chat. Off, the
chat would show an approval card — and a headless run has no page to show
one on, so the 4.0.29 refusal ("I'll need you to approve that in brAIn")
sent the owner looking for something that did not exist.

So the action gate files the call itself as ONE question in brAIn › Today
(`findings_store.add_case`, source `minecraft_approval`, Approve / Deny),
mirrored to Home Assistant's Repairs like every open question and sent to
the phone with the same two buttons where brAIn's notifications go to one.
The run is told the exact sentence to say in the game — where it waits.

Approve runs EXACTLY the call that was asked (`run_call`: the MCP server's
own `tools/call`, so `protected_entities`, the tripwire and every other
chokepoint inside the tool still stand) and the companion tells the person
in the game "Done: …"; Deny, Doesn't apply and an hour with no answer
(`APPROVAL_TTL`) tell them it was not approved. Nothing here asks a model.

`approvals.json` beside the faculty's files is the panel's record of each
one and how it ended, which ⚙ › Minecraft lists.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import facts_store
import minecraft_companion
import numfmt
import textclip

rules = minecraft_companion.rules

SOURCE = "minecraft_approval"
SOURCE_TITLE = "Asked for in Minecraft"
MAX_RECORDS = 30
# The call as a person reads it, one value in it, and how much of it the
# question's own line may take (that line ends with the time, which is what
# makes a second ask a second question).
MAX_WHAT = 160
MAX_VALUE = 60
MAX_LINE_WHAT = 110
MAX_NAMED = 4
RUN_TIMEOUT_S = 90
MCP_SERVER = os.environ.get(
    "BRAIN_MCP_SERVER",
    str(Path(__file__).resolve().parent.parent / "ha-mcp-server" / "ha_mcp_server.py"))
CHANNEL = "minecraft_trusted"


def short_tool(tool: Any) -> str:
    return str(tool or "").rsplit("__", 1)[-1][:60]


def _sources(args: dict) -> list[dict]:
    """Where a call says what it acts on: itself, its data, its target, and
    a target inside the data, which the call's own gates read too."""
    data = args.get("data") if isinstance(args.get("data"), dict) else {}
    return [src for src in (args, data, args.get("target"), data.get("target"))
            if isinstance(src, dict)]


def _entities(args: dict) -> list[str]:
    out: list[str] = []
    for src in _sources(args):
        value = src.get("entity_id")
        for eid in ([value] if isinstance(value, str) else value or []):
            if isinstance(eid, str) and eid not in out:
                out.append(eid[:80])
    return out


_SCOPES = {"area_id": "area", "device_id": "device", "floor_id": "floor",
           "label_id": "label"}
# Named, never shown: the text goes to a phone and back into the game.
_SECRETS = frozenset({"code", "usercode", "user_code", "pin", "password", "token"})


def _hidden(value: Any) -> Any:
    """The value with every secret inside it said to be given."""
    if isinstance(value, dict):
        return {k: "given" if str(k).lower() in _SECRETS else _hidden(v)
                for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_hidden(v) for v in value]
    return value


def _value(value: Any) -> str:
    value = _hidden(value)
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (list, tuple)) and not any(
            isinstance(v, (dict, list, tuple)) for v in value):
        value = ", ".join(str(v) for v in value)
    elif isinstance(value, (dict, list, tuple)):
        value = json.dumps(value, ensure_ascii=False, default=str)
    return textclip.clip(" ".join(str(value).split()), MAX_VALUE)


def _parts(args: dict, said_by: tuple[str, ...]) -> tuple[list[str], list[str]]:
    """The rooms, devices, floors and labels the call acts on, and every
    other value it carries. A light turned off by its room, or a thermostat
    set to 30, is not approved by somebody who was shown neither. `said_by`
    are the call's own arguments its name was said with already."""
    scopes: list[str] = []
    values: list[str] = []
    for src in _sources(args):
        for key, value in src.items():
            if value is None or value in ("", [], {}) or key == "entity_id" \
                    or (src is args and key in said_by) \
                    or any(value is s for s in _sources(args)):
                continue
            said = (_SCOPES.get(key) or str(key).replace("_", " ")) + " " + (
                "given" if str(key).lower() in _SECRETS else _value(value))
            into = scopes if key in _SCOPES else values
            if said not in into:
                into.append(said)
    return scopes, values


def describe(tool: Any, args: Any, devices: dict | None = None) -> str:
    """The call in a few words a person can approve: the service or tool,
    what it acts on and what it sets. Built by code from the call, never a
    model's sentence, and a shortened one says so with "…"."""
    args = args if isinstance(args, dict) else {}
    name = short_tool(tool)
    ents = _entities(args)
    if name == "call_service":
        said_by: tuple[str, ...] = ("domain", "service", "return_response")
        what = f"{args.get('domain') or '?'}.{args.get('service') or '?'}"
    else:
        said_by = ("action",)
        what = (name.split("_", 1)[1] if name.startswith("control_")
                else name.replace("_", " "))
        what = f"{what} {args.get('action') or ''}".strip()
    scopes, values = _parts(args, said_by)
    if len(ents) > MAX_NAMED:
        ents = ents[:MAX_NAMED] + [f"{len(ents) - MAX_NAMED} more"]
    if ents or scopes:
        what += " on " + ", ".join(ents + scopes)
    if values:
        what += " (" + ", ".join(values) + ")"
    what = facts_store.name_registry_ids(what, devices=devices)
    return textclip.clip(" ".join(what.split()), MAX_WHAT)


def as_row(tool: str, args: dict, speaker: dict, now: float, assistant: str,
           devices: dict | None = None) -> dict:
    """The question filed in Needs you."""
    person = str((speaker or {}).get("person") or "A grown-up")[:40]
    what = describe(tool, args, devices)
    local = time.localtime(now)
    stamp = numfmt.house_clock(local.tm_hour, local.tm_min)
    ents = _entities(args)
    return {
        "text": (f"{person} asked in Minecraft: "
                 f"{textclip.clip(what, MAX_LINE_WHAT)} (at {stamp})"),
        "claim": (f"{person} asked {assistant} in Minecraft to do this in the house: {what}. "
                  "Approve and it is done now; Deny and it is not. Nothing happens until "
                  "you answer, and it is dropped after an hour."),
        "detail": "", "fix": "",
        "kind": "question", "severity": "warning", "fixable": False,
        "source": SOURCE, "source_title": SOURCE_TITLE,
        "entity_id": ents[0] if ents else "",
        "minecraft_approval": {
            "tool": str(tool)[:120], "input": args,
            "player": str((speaker or {}).get("player") or "")[:17],
            "person": person, "what": what,
            "asked_at": int(now), "expires_at": int(now + rules.APPROVAL_TTL)},
    }


def same_call(row: dict, tool: str, args: dict, player: str) -> bool:
    ask = (row or {}).get("minecraft_approval") or {}
    return (row.get("source") == SOURCE and ask.get("tool") == tool
            and ask.get("input") == args and ask.get("player") == player)


def expired(row: dict, now: float) -> bool:
    ask = (row or {}).get("minecraft_approval") or {}
    return row.get("source") == SOURCE and now >= float(ask.get("expires_at") or 0)


def line(key: str, what: str = "") -> str:
    return rules.APPROVAL_LINES[key].format(what=what)


# -- the record ⚙ › Minecraft lists ----------------------------------------------
def _path(shared_dir: str | None = None) -> str:
    return os.path.join(rules.folder(shared_dir or minecraft_companion.SHARED_DIR),
                        rules.APPROVALS)


def record(entry: dict, shared_dir: str | None = None) -> None:
    """One approval's state, newest first, keyed on `ts` (the finding's)."""
    path = _path(shared_dir)
    data = rules.read_json(path, {})
    rows = data.get("approvals") if isinstance(data.get("approvals"), list) else []
    rows = [r for r in rows if isinstance(r, dict) and r.get("ts") != entry.get("ts")]
    rules.write_json(path, {"approvals": ([entry] + rows)[:MAX_RECORDS]})


def listing(shared_dir: str | None = None) -> list[dict]:
    data = rules.read_json(_path(shared_dir), {})
    rows = data.get("approvals") if isinstance(data.get("approvals"), list) else []
    return [r for r in rows if isinstance(r, dict)]


# -- carrying out an approved call -------------------------------------------------
def _argv() -> list[str]:
    cmd = ["python3", MCP_SERVER]
    if hasattr(os, "geteuid") and os.geteuid() == 0 and shutil.which("su-exec"):
        cmd = ["su-exec", "claude"] + cmd
    return cmd


def run_call(tool: str, args: dict, timeout: float = RUN_TIMEOUT_S) -> bool:
    """Run the one approved call through the MCP server's own `tools/call`.
    True when the tool answered without an error. The tool's words are not
    returned: they reach the log only, never a player."""
    name = short_tool(tool)
    lines = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": name, "arguments": args if isinstance(args, dict) else {}}},
    ]
    env = {**os.environ, "BRAIN_CHANNEL": CHANNEL}
    env.pop("BRAIN_EXPOSED_ONLY", None)
    env.pop("BRAIN_ASSIST_ACCESS", None)
    try:
        proc = subprocess.run(  # noqa: S603 — fixed argv, the add-on's own server
            _argv(), input="\n".join(json.dumps(x) for x in lines) + "\n",
            capture_output=True, text=True, timeout=timeout, env=env, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    for raw in proc.stdout.splitlines():
        try:
            msg = json.loads(raw)
        except ValueError:
            continue
        if isinstance(msg, dict) and msg.get("id") == 2:
            result = msg.get("result") if isinstance(msg.get("result"), dict) else {}
            return bool(result) and not result.get("isError")
    return False


__all__ = ["SOURCE", "SOURCE_TITLE", "as_row", "describe", "expired", "line", "listing",
           "record", "run_call", "same_call"]
