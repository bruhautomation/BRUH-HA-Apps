#!/usr/bin/env python3
"""A `claude` that answers every message with one fixed line, over stream-json.

The screen check asks a question in the chat and has no Claude account, so
this stands where the CLI would (`BRAIN_CLAUDE_BIN`). It costs nothing, needs
no network, and answers the same way every time.
"""
import json
import os
import sys
import time
import uuid
from pathlib import Path

if "--version" in sys.argv:
    print("0.0.0 (stand-in)")
    raise SystemExit
if sys.argv[1:3] == ["auth", "login"]:
    # Printed as Claude Code 2.1.358 prints it: a terminal link whose query
    # is one opaque word.
    url = "https://claude.ai/oauth/authorize?z-" + "Stand1n_" * 5
    print("Opening browser to sign in…\nIf the browser didn't open, visit:")
    print(f"\x1b]8;;{url}\x07\x1b[94m{url}\x1b[39m\x1b]8;;\x07")
    if input("Paste code here if prompted > ").strip() != "good-code":
        print("Couldn't log in: That code wasn't accepted.")
        raise SystemExit(1)
    folder = Path(os.environ["HOME"]) / ".claude"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ".credentials.json").write_text(json.dumps({"claudeAiOauth": {
        "accessToken": "sk-ant-oat01-" + "s" * 40, "refreshToken": "r" * 40,
        "expiresAt": int(time.time() + 3600) * 1000}}))
    raise SystemExit
SESSION = str(uuid.uuid4())
for i, arg in enumerate(sys.argv[:-1]):
    if arg in ("--session-id", "--resume"):
        SESSION = sys.argv[i + 1]


def say(**event) -> None:
    print(json.dumps({"session_id": SESSION, **event}), flush=True)


for line in sys.stdin:
    try:
        got = json.loads(line)
    except ValueError:
        continue
    if got.get("type") == "control_request":
        say(type="control_response", response={
            "subtype": "success", "request_id": got.get("request_id"), "response": {}})
    if got.get("type") != "user":
        continue
    text = "The stand-in heard you: the kitchen is 21 °C."
    say(type="system", subtype="init", model="stand-in", tools=[], cwd=".")
    say(type="assistant", message={
        "id": f"msg_{uuid.uuid4().hex}", "role": "assistant", "model": "stand-in",
        "content": [{"type": "text", "text": text}],
        "usage": {"input_tokens": 1, "output_tokens": 1}})
    say(type="result", subtype="success", is_error=False, result=text,
        duration_ms=1, num_turns=1, usage={"input_tokens": 1, "output_tokens": 1})
