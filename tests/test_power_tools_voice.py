#!/usr/bin/env python3
"""No Power Tool is reachable from a voice-level agent.

Every brain.* service administers Home Assistant: users, backups, recorder
statistics, integration options, Z-Wave nodes, Thread networks. brAIn
reaches them through the MCP server's `call_service`, so the voice level's
service rule (`_voice_service_refusal`) is what keeps them from the kitchen
satellite, with `_exposure_refusal` refusing a device, area, label or floor
target outright — the two refusals `call_service` asks in turn. This drives
them over EVERY service in the catalog with the
arguments a call would really carry — none, a person, a user, a device, a
group — so a Power Tool added later is covered by having been added.
"""

from __future__ import annotations

import ast
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "brain" / "ha-mcp-server"))
import ha_mcp_server  # noqa: E402


def power_tools() -> list[str]:
    source = (BASE / "brain" / "custom_components" / "brain" / "power_tools.py").read_text()
    return [n.args[0].value for n in ast.walk(ast.parse(source))
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
            and n.func.id == "PowerTool" and n.args
            and isinstance(n.args[0], ast.Constant)]


PAYLOADS = (
    {},
    {"user_id": "abc", "group": "admin"},
    {"entity_id": "person.alex", "device_tracker": ["device_tracker.phone"]},
    {"entity_id": "light.kitchen_group", "add": ["light.hall"]},
    {"device_id": "d1"},
    {"statistic_id": "sensor.grid_import", "adjustment": 1},
    {"config_entry_id": "e1", "options": {"x": 1}},
    {"entity_id": ["automation.morning"], "scope": "automation"},
)


class TestVoiceReachesNoPowerTool(unittest.TestCase):
    def setUp(self):
        self._old = ha_mcp_server.EXPOSED_ONLY
        ha_mcp_server.EXPOSED_ONLY = True
        self.addCleanup(setattr, ha_mcp_server, "EXPOSED_ONLY", self._old)

    def test_every_power_tool_is_refused_on_voice(self):
        tools = power_tools()
        self.assertIn("set_user_group", tools)
        self.assertIn("delete_backups", tools)
        for service in tools:
            for payload in PAYLOADS:
                with self.subTest(service=service, payload=payload):
                    refused = (ha_mcp_server._voice_service_refusal(
                        "brain", service, payload)
                        or ha_mcp_server._exposure_refusal(payload))
                    self.assertIsNotNone(refused)

    def test_brain_is_on_no_voice_allow_list(self):
        self.assertNotIn("brain", ha_mcp_server.VOICE_UNTARGETED)
        self.assertNotIn("brain", ha_mcp_server.VOICE_CROSS_DOMAIN)


class TestVoiceMayShopButNeverBuy(unittest.TestCase):
    """BRUH Browser by voice: start a cart errand and ask how it went, never
    buy and never stop one. Refused before anything reaches the add-on, and
    not shown to a voice turn at all."""

    def setUp(self):
        self._old = ha_mcp_server.EXPOSED_ONLY
        ha_mcp_server.EXPOSED_ONLY = True
        self.addCleanup(setattr, ha_mcp_server, "EXPOSED_ONLY", self._old)
        self.calls = []
        original = ha_mcp_server._browser_request

        def record(method, path, body=None, timeout=20):
            self.calls.append((method, path, body))
            return {"task": {"id": "abc123", "state": "queued"}}

        ha_mcp_server._browser_request = record
        self.addCleanup(setattr, ha_mcp_server, "_browser_request", original)

    def test_buying_and_stopping_are_refused_before_the_add_on_is_asked(self):
        for name, args in (("browser_purchase", {"cart_task": "abc123", "total": 3.0,
                                                 "items": [{"name": "oat milk", "quantity": 1}]}),
                           ("browser_stop", {})):
            with self.subTest(tool=name):
                answer = ha_mcp_server.handle_tool_call(name, args)
                self.assertIn("error", answer)
        self.assertEqual(self.calls, [])

    def test_a_voice_agent_that_sees_the_whole_house_cannot_buy_either(self):
        ha_mcp_server.EXPOSED_ONLY = False
        with patch.dict(os.environ, {"BRAIN_CHANNEL": "voice"}):
            answer = ha_mcp_server.handle_tool_call(
                "browser_purchase", {"cart_task": "abc123", "total": 3.0,
                                     "items": [{"name": "oat milk", "quantity": 1}]})
        self.assertIn("error", answer)
        self.assertEqual(self.calls, [])

    def test_voice_cannot_stop_an_errand_by_starting_one_in_its_place(self):
        answer = ha_mcp_server.handle_tool_call(
            "browser_task", {"errand": "add oat milk", "replace": True})
        self.assertIn("error", answer)
        self.assertEqual(self.calls, [])

    def test_a_status_by_voice_never_holds_the_call_open(self):
        ha_mcp_server.handle_tool_call("browser_status", {"task": "abc123", "wait": 45})
        self.assertEqual(self.calls[0][1], "/api/tasks/abc123")

    def test_a_cart_errand_and_its_status_reach_the_add_on(self):
        ha_mcp_server.handle_tool_call("browser_task", {"errand": "add oat milk"})
        ha_mcp_server.handle_tool_call("browser_status", {})
        self.assertEqual([c[0] for c in self.calls], ["POST", "GET"])
        self.assertIs(self.calls[0][2]["purchase"], False)

    def test_voice_is_not_shown_the_buying_tools(self):
        names = {t["name"] for t in ha_mcp_server.tools_for_channel()}
        self.assertIn("browser_task", names)
        self.assertIn("browser_answer", names)
        self.assertEqual({"browser_purchase", "browser_stop"} & names, set())

    def paused_on(self, question):
        def record(method, path, body=None, timeout=20):
            self.calls.append((method, path, body))
            return {"task": {"id": "abc123", "state": "needs_you", "question": question}}
        ha_mcp_server._browser_request = record

    def test_voice_answers_a_plain_choice(self):
        self.paused_on({"kind": "choice", "text": "Which oat milk?",
                        "options": ["Use Oatly 1L", "Use Alpro 1L"]})
        ha_mcp_server.handle_tool_call("browser_answer", {"task": "abc123",
                                                          "answer": "Use Oatly 1L"})
        self.assertEqual(self.calls[-1][:2], ("POST", "/api/tasks/abc123/answer"))

    def test_voice_never_answers_about_money_or_what_is_done_in_the_browser(self):
        for question, words in (
                ({"kind": "confirm", "text": "Milk is out. Get the dearer one?",
                  "options": ["Yes", "No"], "money": True}, "yes"),
                ({"kind": "choice", "text": "Which delivery slot?",
                  "options": ["Sat £4.50", "Sun £2"]}, "Sat £4.50"),
                ({"kind": "confirm", "text": "Place the order now?", "options": ["Yes", "No"]},
                 "yes"),
                ({"kind": "sign_in", "text": "Sign in to Tesco", "options": []}, "done"),
                ({"kind": "other", "text": "What should it do?", "options": []}, "skip it")):
            with self.subTest(question=question["text"]):
                self.calls.clear()
                self.paused_on(question)
                answer = ha_mcp_server.handle_tool_call("browser_answer",
                                                        {"task": "abc123", "answer": words})
                self.assertIn("error", answer)
                self.assertFalse([c for c in self.calls if c[0] == "POST"])


if __name__ == "__main__":
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    unittest.main()


class ByVoice(unittest.TestCase):
    """A voice agent, and what it asked the add-on to do."""

    def setUp(self):
        self._old = ha_mcp_server.EXPOSED_ONLY
        ha_mcp_server.EXPOSED_ONLY = True
        self.addCleanup(setattr, ha_mcp_server, "EXPOSED_ONLY", self._old)
        self.calls = []
        original = ha_mcp_server._addon_call

        def record(domain, service, data=None, timeout=None):
            self.calls.append((domain, service, data))
            return {"message": "ok"}

        ha_mcp_server._addon_call = record
        self.addCleanup(setattr, ha_mcp_server, "_addon_call", original)


class TestVoiceMayPlayButNeverDeleteALook(ByVoice):
    """BRUH Twinkly by voice: play a look, switch and dim the lights and save
    a look; deleting one is typed. Refused in the tool before the add-on is
    asked, and at call_service for the side door."""

    def test_deleting_a_look_is_refused_before_the_add_on_is_asked(self):
        answer = ha_mcp_server.handle_tool_call("twinkly_design", {"action": "delete",
                                                                   "look": "Quiet Evening"})
        self.assertIn("error", answer)
        self.assertEqual(self.calls, [])

    def test_delete_look_is_refused_at_call_service(self):
        refused = ha_mcp_server._voice_service_refusal("bruh_twinkly", "delete_look",
                                                       {"look": "Quiet Evening"}, [])
        self.assertIsNotNone(refused)

    def test_playing_switching_and_saving_reach_the_add_on(self):
        ha_mcp_server.handle_tool_call("twinkly_control", {"action": "play", "look": "Candlelight"})
        ha_mcp_server.handle_tool_call("twinkly_control", {"action": "brightness", "brightness": 30})
        ha_mcp_server.handle_tool_call("twinkly_control", {"action": "off"})
        ha_mcp_server.handle_tool_call("twinkly_design", {"action": "save", "name": "Slow Warm",
                                                          "style": "twinkle", "kelvin": 2700,
                                                          "speed": 2, "play": True})
        self.assertEqual([c[1] for c in self.calls],
                         ["play_look", "set_brightness", "turn_off", "save_look"])
        for service in ("play_look", "set_brightness", "turn_off", "save_look"):
            with self.subTest(service=service):
                self.assertIsNone(ha_mcp_server._voice_service_refusal(
                    "bruh_twinkly", service, {}, []))


class TestVoiceNeverAddsOrRemovesAnAlbum(ByVoice):
    """BRUH Photos by voice: how an album is doing, and a sync. An album comes
    with a link and goes with its files, so the rest is typed."""

    def test_adding_changing_and_removing_are_refused_in_the_tool_and_at_call_service(self):
        for service, ask in (("add_album", {"action": "add", "link": "https://photos.app.goo.gl/abcdefgh"}),
                             ("change_album", {"action": "change", "album": "Trip", "newest": 50}),
                             ("remove_album", {"action": "remove", "album": "Trip", "photos": "remove"})):
            with self.subTest(service=service):
                self.assertIn("error", ha_mcp_server.handle_tool_call("photos_edit", ask))
                self.assertIsNotNone(ha_mcp_server._voice_service_refusal("bruh_photos", service, {}, []))
        self.assertEqual(self.calls, [])

    def test_reading_and_syncing_reach_the_app(self):
        ha_mcp_server.handle_tool_call("photos_status", {})
        ha_mcp_server.handle_tool_call("photos_edit", {"action": "sync", "album": "Trip"})
        self.assertEqual([c[1] for c in self.calls], ["get_albums", "sync_album"])
        for service in ("get_albums", "sync_album", "stop_sync"):
            self.assertIsNone(ha_mcp_server._voice_service_refusal("bruh_photos", service, {}, []))


class TestVoiceShowsAScreenButNeverSetsOneUp(ByVoice):
    """BRUH Cast by voice: a page on a screen and back. Letting a screen in,
    its settings, the web pages and a picture of one are typed."""

    def test_setting_up_and_looking_are_refused_before_the_add_on_is_asked(self):
        for tool, ask in (("cast_setup", {"action": "approve", "code": "123456"}),
                          ("cast_setup", {"action": "add_page", "name": "x", "url": "http://x.example"}),
                          ("cast_layout", {"action": "save", "text": "pages: []"}),
                          ("cast_look", {"screen": "Kitchen"})):
            self.assertIn("error", ha_mcp_server.handle_tool_call(tool, ask))
        self.assertEqual(self.calls, [])
        for service in ("approve_screen", "connect_device", "set_screen", "remove_screen",
                        "set_page", "remove_page", "room_layout", "look"):
            self.assertIsNotNone(ha_mcp_server._voice_service_refusal("bruh_cast", service, {}, []), service)

    def test_showing_a_page_reaches_the_add_on(self):
        ha_mcp_server.handle_tool_call("cast_show", {"action": "show", "screen": "Kitchen",
                                                     "target": "Cameras", "seconds": 60})
        ha_mcp_server.handle_tool_call("cast_show", {"action": "home", "screen": "Kitchen"})
        self.assertEqual([c[1:] for c in self.calls], [
            ("show", {"screen": "Kitchen", "target": "Cameras", "seconds": 60}),
            ("go_home", {"screen": "Kitchen"})])
        for service in ("show", "go_home"):
            self.assertIsNone(ha_mcp_server._voice_service_refusal("bruh_cast", service, {}, []), service)
