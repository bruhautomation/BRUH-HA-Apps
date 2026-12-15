#!/usr/bin/env python3
"""UserPromptSubmit hook: what brAIn remembers about the message being sent.

The chat had no memory pushed at it at all. Every scheduled run is handed
the facts about the entities it reads (`facts_store.retrieval_block`), and
the face where the most knowledgeable person in the house types the most
was handed the boot-time `/config/CLAUDE.md` and nothing about the message
in front of it. This is that retrieval, for the chat, hung off Claude
Code's own ``UserPromptSubmit`` hook: the CLI pipes ``{session_id,
transcript_path, cwd, hook_event_name, prompt}`` in on stdin and adds
whatever the hook prints as ``additionalContext`` to the turn.

It is wired in both faces of Ask — the chat's own ``--settings`` and the
terminal's (``chat_session.conversation_settings``, the one definition;
``server.TERMINAL_SETTINGS_FILE`` carries it to brain-terminal-start) — and
nowhere else: the project settings file is read by voice and the listeners
too, and a synchronous hook ahead of every voice turn is latency somebody
can hear. The interactive CLI's input adds ``permission_mode``; nothing here
reads it, so a terminal message is answered exactly as a chat one.

Three rules.

**It is plumbing, not a second retrieval.** The panel owns the facts store
and the registry the last checks pass saw, so this asks it
(``POST /api/chat/context`` over loopback, ``explain_change``'s
arrangement) and prints what comes back. A second copy of "which facts
are relevant" here would be a third answer beside the cards' and the
brief's.

**It is bounded.** A message waits on this, so the request has a short
budget well inside the CLI's own hook timeout, and nothing else is done.

**It never blocks the prompt.** For this event exit 2 BLOCKS the message,
and Python exits 2 on its own for a usage error — so every path ends in
``exit 0``, and a failure of any kind adds nothing rather than refusing
what somebody typed.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request

PANEL_URL = os.environ.get("BRAIN_PANEL_URL", "http://127.0.0.1:8099")
# Seconds. The CLI's own ceiling for this hook is longer
# (`chat_session.CONTEXT_HOOK_TIMEOUT`); this is what a message waits at most.
BUDGET_S = float(os.environ.get("BRAIN_CHAT_CONTEXT_BUDGET", "2.0"))
MAX_PROMPT = 4000
MAX_CONTEXT = 4000


def context_for(prompt: str, session_id: str = "") -> str:
    """The panel's answer for this message, or "" for anything else.

    ``session_id`` is the CLI's, passed on so the panel hands one
    conversation each fact once rather than with every message."""
    body = json.dumps({"prompt": str(prompt or "")[:MAX_PROMPT],
                       "session_id": str(session_id or "")[:128],
                       # Whether this conversation is the person's at the
                       # panel or the terminal (the grant the CLI's own
                       # environment carries, `chat_session.
                       # CONVERSATIONS_GRANT`): only then are the recent
                       # conversations handed to it.
                       "conversations": os.environ.get(
                           "BRAIN_CONVERSATIONS", "") == "1"}).encode()
    request = urllib.request.Request(
        f"{PANEL_URL}/api/chat/context", data=body, method="POST",
        headers={"Content-Type": "application/json",
                 # The key that comes with the grant: the panel hands the
                 # recent conversations only to a caller holding it (#1931).
                 "X-Brain-Conversations": os.environ.get(
                     "BRAIN_CONVERSATIONS_KEY", "")})
    # Loopback, never through a proxy an environment happens to name.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=BUDGET_S) as response:
        answer = json.loads(response.read().decode("utf-8", "replace"))
    text = answer.get("context") if isinstance(answer, dict) else ""
    return str(text or "")[:MAX_CONTEXT]


def session_start(event: dict) -> None:
    """``--session-start``, the terminal's SessionStart hook: tell the panel
    which conversation the Claude in this tmux pane holds now (a start, a
    /resume, a /clear), so the chat never resumes it beside the terminal
    (`server.h_terminal_holds`, #1915). Prints nothing; a panel that does not
    answer costs only the tag."""
    pane = os.environ.get("TMUX_PANE", "")
    session_id = event.get("session_id") if isinstance(event, dict) else ""
    if not pane or not isinstance(session_id, str) or not session_id:
        return
    request = urllib.request.Request(
        f"{PANEL_URL}/api/terminal/holds", method="POST",
        data=json.dumps({"pane": pane, "session_id": session_id[:128]}).encode(),
        headers={"Content-Type": "application/json",
                 "X-Brain-Conversations": os.environ.get(
                     "BRAIN_CONVERSATIONS_KEY", "")})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=BUDGET_S):
        pass


def main(stdin=None, stdout=None) -> int:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    if "--session-start" in sys.argv[1:]:
        try:
            session_start(json.loads(stdin.read() or "{}"))
        except Exception:  # noqa: BLE001 — a hook that fails adds nothing
            pass
        return 0
    try:
        event = json.loads(stdin.read() or "{}")
        prompt = event.get("prompt") if isinstance(event, dict) else ""
        if not isinstance(prompt, str) or not prompt.strip():
            return 0
        text = context_for(prompt, event.get("session_id") or "")
        if text.strip():
            stdout.write(json.dumps({"hookSpecificOutput": {
                "hookEventName": "UserPromptSubmit",
                "additionalContext": text,
            }}))
    except Exception:  # noqa: BLE001 — a hook that fails adds nothing
        return 0
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception:  # noqa: BLE001
        code = 0
    sys.exit(code)
