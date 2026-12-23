#!/usr/bin/env python3
"""An "are you human" check is ticked only after a person says yes.

When an errand driven like a person stops at the plain checkbox, BRUH
Browser makes a one-time code that rides only in the phone notification's
"Yes, I'm here" button (through brAIn). The box is clicked only for that
code, once, within its time, or for the panel's own button pressed by a
person on the page; never for brAIn's token alone, never from anything
brAIn can read (the code is in no errand row), never on another errand's
browser, and never when the page has changed since it asked.
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BASE = Path(__file__).resolve().parent.parent
PANEL = BASE / "bruh-browser" / "panel"
BRAIN_PANEL = BASE / "brain" / "panel"
TOKEN = "t" * 48
VIEW = bytes(range(256))


def _load():
    sys.path.insert(0, str(PANEL))
    try:
        import runner
        import tasks
        spec = importlib.util.spec_from_file_location("bruh_browser_server_human",
                                                      PANEL / "server.py")
        server = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(server)
    finally:
        sys.path.remove(str(PANEL))
    return runner, tasks, server


runner, tasks, server = _load()


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


class FakeChrome:
    def __init__(self):
        self.anonymous = None


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.clock = Clock()
        self.paused = []
        self.view = VIEW

        def run(task, progress, stop):
            return {"state": "needs_you", "needs_you": "Amazon asks whether you are human.",
                    "session_id": "s1",
                    "question": runner.clean_question({
                        "kind": "captcha", "text": "Amazon asks whether you are human.",
                        "checkbox": {"coordinate": [300, 400],
                                     "target": "the I'm not a robot checkbox"}})}
        self.errs = tasks.Errands(Path(self.tmp.name) / "tasks.json", run,
                                  lambda: {"control": "direct"},
                                  on_pause=self.paused.append,
                                  look=lambda _c: self.view, now=self.clock)
        row, why = self.errs.create("reorder coffee", control="direct")
        self.assertEqual(why, "")
        self.id = row["id"]
        self.errs.run_one()
        self.chrome = FakeChrome()
        self.chrome.anonymous = self.id
        self.clicks = []

    def tearDown(self):
        self.tmp.cleanup()

    @property
    def code(self):
        return self.paused[-1]["human_check_code"]

    def tap(self, code):
        with patch.object(server.time, "sleep", lambda _s: None):
            return server.click_human_check(
                self.chrome, self.errs, self.id, code, look=lambda _c: self.view,
                click=self.clicks.append)


class TestOnlyAPersonsYesTicksIt(Base):
    def test_the_right_code_clicks_once_and_the_errand_carries_on(self):
        done, said = self.tap(self.code)
        self.assertTrue(done, said)
        self.assertEqual(self.clicks, [{"action": "left_click", "coordinate": [300, 400],
                                        "target": "the I'm not a robot checkbox"}])
        self.assertEqual(self.errs.get(self.id)["state"], "queued")
        done, _ = self.tap(self.code)
        self.assertFalse(done)
        self.assertEqual(len(self.clicks), 1)

    def test_a_wrong_or_late_code_clicks_nothing(self):
        for code in ("0" * 32, "", self.code[:-1] + "x"):
            self.assertFalse(self.tap(code)[0], code)
        self.clock.t += tasks.HUMAN_CHECK_S + 1
        self.assertFalse(self.tap(self.code)[0])
        self.assertEqual(self.clicks, [])

    def test_another_browser_or_a_changed_page_is_not_clicked(self):
        self.chrome.anonymous = "aaaaaaaaaaaa"
        self.assertFalse(self.tap(self.code)[0])
        self.setUp()
        self.view = bytes(255 - b for b in VIEW)
        self.assertFalse(self.tap(self.code)[0])
        self.assertEqual(self.clicks, [])

    def test_no_code_for_a_puzzle_or_the_extension(self):
        def run(task, progress, stop):
            return {"state": "needs_you", "session_id": "s",
                    "question": runner.clean_question({"kind": "captcha", "text": "Pick the buses"})}
        paused = []
        errs = tasks.Errands(Path(self.tmp.name) / "t2.json", run, lambda: {},
                             on_pause=paused.append, look=lambda _c: VIEW, now=self.clock)
        for control in ("direct", "extension"):
            row, _ = errs.create("x", control=control)
            errs.run_one()
            self.assertNotIn("human_check_code", paused[-1])
            self.assertFalse(errs.human_yes(row["id"], None)[0])


class TestTheCodeIsNeverWhereBrainCanReadIt(Base):
    def ask(self, method, path, body=None, header=None, ingress=True):
        from aiohttp.test_utils import TestClient, TestServer
        token_file = Path(self.tmp.name) / "api_token"
        token_file.write_text(TOKEN)

        async def go():
            app = server.build_app(chrome=self.chrome, errs=self.errs, ticker=False)
            async with TestClient(TestServer(app)) as client:
                res = await client.request(method, path, json=body,
                                           headers={"Authorization": header} if header else {})
                return res.status, await res.text()
        peers = frozenset({"127.0.0.1", "::1"}) if ingress else frozenset()
        with patch.object(server, "INGRESS_PEERS", peers), \
                patch.object(server, "TOKEN_FILE", token_file), \
                patch.object(server, "click_human_check",
                             lambda c, e, t, code: (bool(code), "ok")):
            server._TOKEN.update(mtime=None, value=None)
            return asyncio.run(go())

    def test_brains_token_reads_no_code_and_cannot_press_the_panels_button(self):
        for path in ("/api/tasks", f"/api/tasks/{self.id}", "/api/tasks/current"):
            status, text = self.ask("GET", path, header="Bearer " + TOKEN, ingress=False)
            self.assertEqual(status, 200, path)
            self.assertNotIn(self.code, text)
        status, _ = self.ask("POST", f"/api/tasks/{self.id}/human-yes", {},
                             "Bearer " + TOKEN, ingress=False)
        self.assertEqual(status, 403)
        status, _ = self.ask("POST", f"/api/tasks/{self.id}/human-check", {},
                             "Bearer " + TOKEN, ingress=False)
        self.assertEqual(status, 400)

    def test_the_stored_errands_hold_no_code(self):
        text = (Path(self.tmp.name) / "tasks.json").read_text()
        self.assertNotIn(self.code, text)
        self.assertNotIn(self.code, json.dumps(self.errs.get(self.id)))


class TestBrainPassesOnOnlyItsOwnButton(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(BRAIN_PANEL))
        try:
            import sibling_login
        finally:
            sys.path.remove(str(BRAIN_PANEL))
        self.login = sibling_login

    def test_only_a_well_formed_button_is_read(self):
        code = "ab" * 16
        action = self.login.human_action("0123456789ab", code)
        self.assertEqual(self.login.parse_human_action(action), ("0123456789ab", code))
        for bad in ("brain.fixed.12", "bruh_browser_human.x.y", f"bruh_browser_human..{code}",
                    f"bruh_browser_human.0123456789ab.{code}.extra",
                    f"bruh_browser_human.0123456789ab.{code[:-1]}Z", ""):
            self.assertIsNone(self.login.parse_human_action(bad), bad)
        self.assertEqual(self.login.human_code({"human_check": {"code": "not hex"}}), "")


if __name__ == "__main__":
    unittest.main()
