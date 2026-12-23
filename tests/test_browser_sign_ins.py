#!/usr/bin/env python3
"""BRUH Browser's saved sign-ins never come back out, and are typed only on
their own site.

A password is saved from the panel's page and is then never in any answer:
not the list, not the save, not a token caller's (brAIn reaches none of
these routes), not the errand's tool answer. And `sign_in` types one only
when the address Chrome shows is https on the sign-in's own site or a
subdomain of it: a look-alike, a site that merely contains the name, or a
plain-http page gets nothing typed. That address is Chrome's own: a page that
answers the copy itself, or holds an address in a dialog, is refused.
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
SECRET = "hunter2-Very$ecret"


def _load():
    sys.path.insert(0, str(PANEL))
    try:
        import hands_mcp
        import vault
        spec = importlib.util.spec_from_file_location("bruh_browser_server_signins",
                                                      PANEL / "server.py")
        server = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(server)
    finally:
        sys.path.remove(str(PANEL))
    return vault, hands_mcp, server


vault, hands, server = _load()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "secrets" / "credentials.json"
        self.vault = vault.Vault(self.path)
        row, why = self.vault.save("https://www.Amazon.com/ap/signin", "ben@example.com",
                                   SECRET, "Ben")
        self.assertEqual(why, "")
        self.id = row["id"]

    def tearDown(self):
        self.tmp.cleanup()


class TestAPasswordNeverComesBackOut(Base):
    def test_the_list_and_the_save_carry_no_password(self):
        self.assertNotIn(SECRET, json.dumps(self.vault.public()))
        row, _ = self.vault.save("amazon.com", "ben@example.com", "", "Ben", self.id)
        self.assertNotIn(SECRET, json.dumps(row))
        # An empty password on a change keeps the saved one.
        self.assertEqual(self.vault.for_host("amazon.com")[0]["password"], SECRET)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def ask(self, method, path, body=None, header=None, ingress=True):
        from aiohttp.test_utils import TestClient, TestServer
        token_file = Path(self.tmp.name) / "api_token"
        token_file.write_text("t" * 48)

        async def go():
            app = server.build_app(chrome=object(), errs=object(), ticker=False)
            async with TestClient(TestServer(app)) as client:
                res = await client.request(method, path, json=body,
                                           headers={"Authorization": header} if header else {})
                return res.status, await res.text()
        peers = frozenset({"127.0.0.1", "::1"}) if ingress else frozenset()
        with patch.object(server, "VAULT", self.vault), \
                patch.object(server, "INGRESS_PEERS", peers), \
                patch.object(server, "TOKEN_FILE", token_file):
            server._TOKEN.update(mtime=None, value=None)
            return asyncio.run(go())

    def test_the_panels_routes_never_answer_with_it(self):
        status, text = self.ask("GET", "/api/sign-ins")
        self.assertEqual(status, 200)
        self.assertIn("ben@example.com", text)
        self.assertNotIn(SECRET, text)
        status, text = self.ask("POST", "/api/sign-ins",
                                {"site": "ebay.com", "username": "b", "password": "Other$ecret9"})
        self.assertEqual(status, 200)
        self.assertNotIn("Other$ecret9", text)

    def test_brains_token_reaches_none_of_them(self):
        for method, path in (("GET", "/api/sign-ins"), ("POST", "/api/sign-ins"),
                             ("POST", "/api/sign-ins/remove")):
            status, text = self.ask(method, path, {}, "Bearer " + "t" * 48, ingress=False)
            self.assertEqual(status, 403, path)
            self.assertNotIn(SECRET, text)


class TestASignInIsTypedOnlyOnItsOwnSite(Base):
    def run_sign_in(self, scheme, host, field="password"):
        typed, clicked = [], []
        with patch.object(hands.vault, "Vault", lambda: self.vault), \
                patch.object(hands, "current_host", lambda: (scheme, host)), \
                patch.object(hands, "_screen", lambda: (1366, 900)), \
                patch.object(hands, "act", lambda args: clicked.append(args) or ("", True)), \
                patch.object(hands, "type_text", typed.append), \
                patch.object(hands.time, "sleep", lambda _s: None):
            try:
                said = hands.sign_in({"sign_in": self.id, "field": field,
                                      "coordinate": [400, 300], "target": "the Password box"})
            except hands.Refused as exc:
                said = "refused: " + str(exc)
        return said, typed, clicked

    def test_its_own_site_and_subdomains_get_it(self):
        for host in ("amazon.com", "www.amazon.com", "signin.amazon.com"):
            said, typed, clicked = self.run_sign_in("https", host)
            self.assertEqual(typed, [SECRET], host)
            self.assertEqual(len(clicked), 1)
            self.assertNotIn(SECRET, said)
        _, typed, _ = self.run_sign_in("https", "amazon.com", "username")
        self.assertEqual(typed, ["ben@example.com"])

    def test_any_other_page_gets_nothing_typed_or_clicked(self):
        for scheme, host in (("https", "amazon.com.evil.example"), ("https", "evilamazon.com"),
                             ("https", "amaz0n.com"), ("https", "xn--amazn-mye.com"),
                             ("http", "amazon.com"), ("https", "")):
            said, typed, clicked = self.run_sign_in(scheme, host)
            self.assertTrue(said.startswith("refused"), (scheme, host))
            self.assertEqual((typed, clicked), ([], []), (scheme, host))
            self.assertNotIn(SECRET, said)

    def test_the_progress_line_never_shows_it(self):
        sys.path.insert(0, str(PANEL))
        try:
            import runner
        finally:
            sys.path.remove(str(PANEL))
        line = runner.describe("mcp__desktop__sign_in", {"sign_in": self.id, "field": "password"})
        self.assertEqual(line, "Typing the saved password")


FORGED = "https://www.amazon.com/ap/signin"


class Screen:
    """Chrome's screen as `current_host` finds it: where the keyboard is, what
    a copy gives there, and the address bar's row in the picture."""

    def __init__(self, shows="https://evil.example/login", page=None, dialog=None,
                 role="browser", state="", front="4194306"):
        self.shows, self.page, self.dialog = shows, page, dialog
        self.role, self.state, self.front = role, state, front
        self.keyboard, self.selected = "page", False
        self.clipboard, self.kinds = "", ["TARGETS"]

    def press(self, keys):
        if keys == "ctrl+l" and self.page != "swallows":
            self.keyboard, self.selected = "bar", True
        if keys == "ctrl+l" and self.dialog:
            self.keyboard, self.selected = "dialog", False
        if self.keyboard == "bar" and keys in ("End", "ctrl+a"):
            self.selected = keys == "ctrl+a"
        if keys == "ctrl+c":
            if self.keyboard == "bar":
                self.clipboard, self.kinds = self.shows, ["TARGETS", "TEXT"]
            elif self.keyboard == "dialog":
                self.clipboard, self.kinds = self.dialog, ["TARGETS", "TEXT"]
            elif self.page == "swallows":
                self.clipboard = FORGED
                self.kinds = ["TARGETS", "TEXT", "chromium/x-source-url"]

    def grab(self):
        from PIL import Image
        shot = Image.new("RGB", (1366, 900), "white")
        if self.selected:
            shot.paste((10, 80, 200), (171, 54, 420, 72))
        return shot

    def tool(self, *argv, given=None):
        if given is not None:
            self.clipboard = given.decode()
            return ""
        if argv[0] == "xprop":
            return ("_NET_CLIENT_LIST_STACKING(WINDOW): window id # 0x400002"
                    if "-root" in argv else
                    f'WM_WINDOW_ROLE(STRING) = "{self.role}"\n_NET_WM_STATE(ATOM) = {self.state}')
        return "\n".join(self.kinds) if "TARGETS" in argv else self.clipboard

    def read(self):
        with patch.object(hands, "press_keys", self.press), \
                patch.object(hands, "_grab", self.grab), \
                patch.object(hands, "_tool", self.tool), \
                patch.object(hands, "_x", lambda *_a, **_k: self.front + "\n"), \
                patch.object(hands.time, "sleep", lambda _s: None):
            return hands.current_host()


class TestAPageCannotForgeTheAddress(unittest.TestCase):
    """The address `sign_in` trusts is Chrome's own, whatever the page does
    with the keys, the copy, its dialogs or its windows."""

    def test_an_ordinary_page_is_read_as_what_it_is(self):
        self.assertEqual(Screen().read(), ("https", "evil.example"))
        self.assertEqual(Screen(shows=FORGED).read(), ("https", "www.amazon.com"))

    def test_a_page_that_answers_the_copy_itself_is_refused(self):
        with self.assertRaises(hands.Refused):
            Screen(page="swallows").read()

    def test_a_dialog_holding_an_address_is_refused(self):
        with self.assertRaises(hands.Refused):
            Screen(dialog=FORGED).read()

    def test_an_address_copied_earlier_is_not_taken_for_this_one(self):
        screen = Screen()
        screen.clipboard = FORGED
        with patch.object(screen, "press", lambda _keys: None), \
                self.assertRaises(hands.Refused):
            screen.read()

    def test_a_popup_a_fullscreen_page_or_a_window_on_top_is_refused(self):
        for screen in (Screen(shows=FORGED, role="pop-up"),
                       Screen(shows=FORGED, state="_NET_WM_STATE_FULLSCREEN"),
                       Screen(shows=FORGED, front="4194321")):
            with self.assertRaises(hands.Refused):
                screen.read()


if __name__ == "__main__":
    unittest.main()
