"""brAIn lends its Claude account sign-in to BRUH Browser, and only that.

A secret leaving brAIn: the route answers nobody but BRUH Browser's own
token, the refresh token never leaves, and a token that is not the account's
sign-in is never lent. On BRUH Browser's side, a sign-in made there is never
replaced by a borrowed one.
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from panel_case import PanelCase

BASE = Path(__file__).resolve().parent.parent
BROWSER_PANEL = BASE / "bruh-browser" / "panel"
TOKEN = "t" * 43


def _account(path: Path, *, left_s: float = 3600, token: str = "sk-ant-oat01-access"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"claudeAiOauth": {
        "accessToken": token, "refreshToken": "sk-ant-ort01-refresh",
        "refreshTokenExpiresAt": 9999999999999,
        "expiresAt": int((time.time() + left_s) * 1000),
        "scopes": ["user:inference"], "subscriptionType": "max"}}))


class TestBrainLendsOnlyToBruhBrowser(PanelCase):
    def setUp(self):
        super().setUp()
        import engine
        import sibling_login
        tmp = Path(self.tmp.name)
        self.creds = tmp / "claude" / ".credentials.json"
        self.token_file = tmp / "api_token"
        self.token_file.write_text(TOKEN)
        self._patches = [
            patch.object(sibling_login, "BROWSER_TOKEN_FILE", str(self.token_file)),
            patch.object(engine, "_credentials_path", lambda: str(self.creds)),
            patch.object(engine, "get_auth", lambda: None),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        super().tearDown()

    def ask(self, header=None):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer

        async def go():
            app = web.Application()
            app.router.add_get("/api/sibling/claude-login",
                               self.server.h_sibling_claude_login)
            async with TestClient(TestServer(app)) as client:
                res = await client.get(
                    "/api/sibling/claude-login?need=600",
                    headers={"Authorization": header} if header else {})
                return res.status, await res.text()
        return asyncio.run(go())

    def test_nobody_without_bruh_browsers_token_is_answered(self):
        _account(self.creds)
        for header in (None, "Bearer ", "Bearer wrong" + "x" * 40, TOKEN,
                       "Basic " + TOKEN):
            status, text = self.ask(header)
            self.assertEqual(status, 403, header)
            self.assertNotIn("sk-ant-", text)

    def test_a_missing_or_short_token_file_lends_to_nobody(self):
        _account(self.creds)
        self.token_file.write_text("")
        self.assertEqual(self.ask("Bearer ")[0], 403)
        self.token_file.write_text("short")
        self.assertEqual(self.ask("Bearer short")[0], 403)
        self.token_file.unlink()
        self.assertEqual(self.ask("Bearer " + TOKEN)[0], 403)

    def test_the_refresh_token_never_leaves(self):
        _account(self.creds)
        status, text = self.ask("Bearer " + TOKEN)
        self.assertEqual(status, 200)
        self.assertNotIn("sk-ant-ort01-refresh", text)
        self.assertNotIn("refresh", text.lower())
        self.assertEqual(json.loads(text)["claudeAiOauth"]["accessToken"],
                         "sk-ant-oat01-access")

    def test_a_token_that_is_not_the_account_sign_in_is_never_lent(self):
        import engine
        with patch.object(engine, "get_auth",
                          lambda: {"type": "oauth_token", "value": "sk-ant-oat01-setup"}):
            status, text = self.ask("Bearer " + TOKEN)
        self.assertEqual(status, 409)
        self.assertNotIn("sk-ant-", text)
        self.assertEqual(json.loads(text)["reason"], "not_account")


def _browser_login():
    sys.path.insert(0, str(BROWSER_PANEL))
    try:
        spec = importlib.util.spec_from_file_location(
            "bruh_browser_brain_login", BROWSER_PANEL / "brain_login.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(BROWSER_PANEL))
    return module


class TestBruhBrowserKeepsWhatItBorrows(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {"HOME": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)
        self.module = _browser_login()
        self.asked = []

    def login(self, status=200, answer=None):
        def fetch(need_s, renew):
            self.asked.append(need_s)
            return status, answer if answer is not None else {"ok": True, "claudeAiOauth": {
                "accessToken": "sk-ant-oat01-lent", "refreshToken": "must-not-be-kept",
                "expiresAt": int((time.time() + 7200) * 1000), "subscriptionType": "max"}}
        return self.module.BrainLogin(Path(self.tmp.name) / "token", fetch=fetch)

    def test_a_sign_in_made_here_is_never_replaced(self):
        creds = self.module.credentials_path()
        _account(creds, token="sk-ant-oat01-own")
        before = creds.read_text()
        login = self.login()
        self.assertIsNone(login.ensure(1800))
        login.peek()
        self.assertEqual(creds.read_text(), before)
        self.assertEqual(self.asked, [])

    def test_what_is_borrowed_is_kept_private_and_without_a_refresh_token(self):
        self.assertIsNone(self.login().ensure(1800))
        creds = self.module.credentials_path()
        text = creds.read_text()
        self.assertIn("sk-ant-oat01-lent", text)
        self.assertNotIn("refresh", text.lower())
        self.assertEqual(creds.stat().st_mode & 0o077, 0)
        self.assertEqual(self.module.state()["mode"], "brain")
        self.assertGreaterEqual(self.asked[0], 1800)

    def test_no_sign_in_fails_the_errand_with_brains_reason(self):
        why = self.login(409, {"ok": False, "error": "brAIn is signed in with a token."}).ensure(1800)
        self.assertIn("brAIn is signed in with a token.", why)
        self.assertFalse(self.module.credentials_path().exists())


if __name__ == "__main__":
    unittest.main()
