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


class TestAStuckErrandsPictureGoesOnlyWhereBrainSendsIt(PanelCase):
    """BRUH Browser asks brAIn to tell a phone, with a picture of a browser
    signed in to the household's sites."""
    JPEG = "/9j/4AAQSkZJRgABAQ=="

    def setUp(self):
        super().setUp()
        import ha_data
        import sibling_login
        tmp = Path(self.tmp.name)
        self.token_file = tmp / "api_token"
        self.token_file.write_text(TOKEN)
        self.pictures = tmp / "media"
        self.sent = []

        async def send(service, title, message, timeout=15, data=None):
            self.sent.append({"service": service, "title": title, "message": message,
                              "data": data or {}})

        self.service = "mobile_app_phone"
        self._patches = [
            patch.object(sibling_login, "BROWSER_TOKEN_FILE", str(self.token_file)),
            patch.object(sibling_login, "HELP_DIR", str(self.pictures)),
            patch.object(ha_data, "send_notification", send),
            patch.object(self.server, "_findings_notify_target",
                         lambda: (self.service, "warning")),
        ]
        for p in self._patches:
            p.start()
        self.server._BROWSER_HELP_LAST["at"] = 0.0

    def tearDown(self):
        for p in self._patches:
            p.stop()
        super().tearDown()

    def ask(self, body, header="Bearer " + TOKEN):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer

        async def go():
            app = web.Application()
            app.router.add_post("/api/sibling/browser-help",
                                self.server.h_sibling_browser_help)
            async with TestClient(TestServer(app)) as client:
                res = await client.post("/api/sibling/browser-help", json=body,
                                        headers={"Authorization": header} if header else {})
                return res.status, await res.json()
        self.server._BROWSER_HELP_LAST["at"] = 0.0
        return asyncio.run(go())

    def body(self, **more):
        return {"task": "abc123", "kind": "captcha", "text": "Tick the box",
                "slug": "a0d7b954_bruh-browser", "image": self.JPEG, **more}

    def test_nobody_without_bruh_browsers_token_reaches_a_phone(self):
        for header in (None, "Bearer wrong" + "x" * 40, TOKEN):
            status, _ = self.ask(self.body(), header)
            self.assertEqual(status, 403)
        self.assertEqual(self.sent, [])
        self.assertFalse(self.pictures.exists())

    def test_the_companion_app_gets_the_picture_and_the_link(self):
        status, answer = self.ask(self.body())
        self.assertEqual((status, answer["picture"]), (200, True))
        data = self.sent[0]["data"]
        self.assertTrue(data["image"].startswith("/media/local/"))
        self.assertEqual(data["url"], "/hassio/ingress/a0d7b954_bruh-browser")
        self.assertEqual(len(list(self.pictures.iterdir())), 1)

    def test_another_notifier_gets_words_and_no_picture_is_kept(self):
        self.service = "telegram_family"
        status, answer = self.ask(self.body())
        self.assertEqual((status, answer["picture"]), (200, False))
        self.assertEqual(self.sent[0]["data"], {})
        self.assertFalse(self.pictures.exists())

    def test_what_is_not_a_picture_or_names_another_page_is_dropped(self):
        status, answer = self.ask(self.body(image="aGVsbG8gd29ybGQ=",
                                            slug="../../config/www"))
        self.assertEqual((status, answer["picture"]), (200, False))
        self.assertNotIn("image", self.sent[0]["data"])
        self.assertNotIn("url", self.sent[0]["data"])

    def test_old_pictures_do_not_pile_up(self):
        import sibling_login
        self.pictures.mkdir()
        for i in range(30):
            (self.pictures / f"old{i}.jpg").write_bytes(b"x")
        old = self.pictures / "ancient.jpg"
        old.write_bytes(b"x")
        os.utime(old, (1, 1))
        self.ask(self.body())
        names = [p.name for p in self.pictures.iterdir()]
        self.assertLessEqual(len(names), sibling_login.HELP_KEEP)
        self.assertNotIn("ancient.jpg", names)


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
