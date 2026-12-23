"""An approval card answers the request it shows, and every request gets one.

Claude Code asks for permission once per tool, and it runs tools side by
side: two requests can arrive together, and it waits for an answer to each.
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "brain" / "panel"))

import chat_session  # noqa: E402


class _Pipe:
    def __init__(self):
        self.answers = []

    def write(self, data: bytes) -> None:
        response = json.loads(data)["response"]
        self.answers.append((response["request_id"],
                             response["response"]["behavior"],
                             response["response"].get("updatedInput")))

    async def drain(self) -> None:
        pass


class _Proc:
    returncode = None

    def __init__(self):
        self.stdin = _Pipe()


def _ask(rid: str, url: str) -> dict:
    return {"type": "control_request", "request_id": rid, "request": {
        "subtype": "can_use_tool", "tool_name": "WebFetch",
        "input": {"url": url}}}


class ApprovalCards(unittest.TestCase):
    def run_session(self, scenario) -> list:
        async def go():
            session = chat_session.ChatSession()
            session.proc = _Proc()
            await scenario(session)
            answers = session.proc.stdin.answers
            session._permission_queue.clear()
            session._drop_pending_permission()
            return answers

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(chat_session, "TRANSCRIPT_DIR", tmp):
            return asyncio.run(go())

    def test_two_at_once_each_get_their_own_answer(self):
        async def scenario(s):
            s._take_permission_request(_ask("a", "https://a.example"))
            s._take_permission_request(_ask("b", "https://b.example"))
            self.assertEqual(s.pending_permission["id"], "a")
            await s.respond_permission("a", False)
            # A second press on the first card never lands on the next one.
            with self.assertRaises(ValueError):
                await s.respond_permission("a", True)
            self.assertEqual(s.pending_permission["id"], "b")
            await s.respond_permission("b", True)
            self.assertIsNone(s.pending_permission)

        self.assertEqual(self.run_session(scenario), [
            ("a", "deny", None),
            ("b", "allow", {"url": "https://b.example"})])


if __name__ == "__main__":
    unittest.main()
