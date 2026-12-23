#!/usr/bin/env python3
"""Tests for the protected-entity policy in the MCP server.

DENIED_SERVICES restricts a channel; PROTECTED_ENTITIES restricts an
entity for every channel. Both are enforced in ``call_service``, the one
chokepoint every acting tool routes through, so the tests here drive
``call_service`` and the control_* tools rather than the helper — a helper
that answers correctly while the chokepoint forgets to ask it is the
bypass these tests exist to catch.
"""

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "brain", "ha-mcp-server"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "brain", "panel"))

import ha_mcp_server  # noqa: E402



def service_posts(api):
    """The calls that reached Core as a service call. The chokepoint also
    reads each named entity's state first (the before-state the action
    ledger records), and those GETs are not the call being asserted."""
    return [c for c in api.call_args_list
            if str(c.args[0] if c.args else c.kwargs.get("endpoint", ""))
            .startswith("/api/services/")]

class ProtectedCase(unittest.TestCase):
    def setUp(self):
        self._denied = ha_mcp_server.DENIED_SERVICES
        self._protected = ha_mcp_server.PROTECTED_ENTITIES
        ha_mcp_server.DENIED_SERVICES = []
        ha_mcp_server.PROTECTED_ENTITIES = ["lock.front_door", "alarm_control_panel.*"]
        ha_mcp_server._PROTECTED_SCOPES.update(at=0.0, areas=set(), devices=set())

    def tearDown(self):
        ha_mcp_server.DENIED_SERVICES = self._denied
        ha_mcp_server.PROTECTED_ENTITIES = self._protected
        ha_mcp_server._PROTECTED_SCOPES.update(at=0.0, areas=set(), devices=set())


class TestEntityTargets(ProtectedCase):
    @patch("ha_mcp_server.ha_api_request")
    def test_every_way_of_naming_the_entity_is_refused(self, mock_api):
        for payload in (
            {"entity_id": "lock.front_door"},
            {"entity_id": ["light.x", "lock.front_door"]},
            {"entity_id": "light.x, lock.front_door"},
            {"target": {"entity_id": "LOCK.FRONT_DOOR"}},
            {"entity_id": "all"},
        ):
            result = ha_mcp_server.call_service("lock", "unlock", payload)
            self.assertIn("error", result, payload)
            self.assertIn("protected", result["error"], payload)
        mock_api.assert_not_called()

    @patch("ha_mcp_server.ha_api_request")
    def test_a_domain_pattern_covers_the_whole_domain(self, mock_api):
        result = ha_mcp_server.call_service(
            "alarm_control_panel", "alarm_disarm",
            {"entity_id": "alarm_control_panel.house", "code": "1234"})
        self.assertIn("error", result)
        mock_api.assert_not_called()

    @patch("ha_mcp_server.ha_api_request")
    def test_an_unprotected_entity_still_works(self, mock_api):
        mock_api.return_value = {"ok": True}
        ha_mcp_server.call_service("lock", "unlock", {"entity_id": "lock.shed"})
        self.assertEqual(len(service_posts(mock_api)), 1)

    @patch("ha_mcp_server.ha_api_request")
    def test_the_control_tools_route_through_the_policy(self, mock_api):
        result = ha_mcp_server.control_lock("lock.front_door", "unlock")
        self.assertIn("error", result)
        mock_api.assert_not_called()

    @patch("ha_mcp_server.ha_api_request")
    def test_the_meta_service_cannot_bypass_it(self, mock_api):
        result = ha_mcp_server.call_service(
            "homeassistant", "turn_on", {"entity_id": "lock.front_door"})
        self.assertIn("error", result)
        mock_api.assert_not_called()

    @patch("ha_mcp_server.ha_api_request")
    def test_a_registry_service_naming_the_entity_is_refused_too(self, mock_api):
        # "protected" means hands off, not "hands off unless it is a rename"
        result = ha_mcp_server.call_service(
            "brain", "rename_entity", {"entity_id": "lock.front_door", "name": "x"})
        self.assertIn("error", result)
        mock_api.assert_not_called()

    @patch("ha_mcp_server.ha_api_request")
    def test_nothing_changes_with_an_empty_list(self, mock_api):
        ha_mcp_server.PROTECTED_ENTITIES = []
        mock_api.return_value = {"ok": True}
        ha_mcp_server.call_service("lock", "unlock", {"entity_id": "lock.front_door"})
        ha_mcp_server.call_service("light", "turn_on", {"area_id": "garage"})
        self.assertEqual(len(service_posts(mock_api)), 2)


class TestTargetsThisProcessCannotResolve(ProtectedCase):
    """Two more ways to reach a protected entity without naming it.

    Both used to pass: an event is not a service call and never reached
    `_protected_target`, and a meta-call with no target at all came back
    None from it, while `_meta_call_denied` — one function up, about the
    deny-list — has always read that same payload as "every entity".
    """

    @patch("ha_mcp_server.ha_api_request")
    def test_an_event_is_refused_while_anything_is_protected(self, mock_api):
        """An event reaches the house through whichever automations listen
        for it, and one of those may act on the lock — nothing here can
        tell which, so it is the label/floor rule: unresolvable, refused."""
        for event, data in (("custom_event", {"x": 1}),
                            ("unlock_the_door", None),
                            ("nothing_to_do_with_locks", {"room": "kitchen"})):
            with self.subTest(event=event):
                result = ha_mcp_server.fire_event(event, data)
                self.assertIn("error", result)
                self.assertIn("protected", result["error"])
        mock_api.assert_not_called()

    @patch("ha_mcp_server.ha_api_request")
    def test_the_event_goes_through_with_nothing_protected(self, mock_api):
        ha_mcp_server.PROTECTED_ENTITIES = []
        mock_api.return_value = {"ok": True}
        result = ha_mcp_server.fire_event("custom_event", {"x": 1})
        self.assertNotIn("error", result)
        mock_api.assert_called_once()

    @patch("ha_mcp_server.ha_api_request")
    def test_the_event_is_refused_through_the_dispatcher_too(self, mock_api):
        """The tool table is what a Claude run reaches, not the function."""
        fn = getattr(ha_mcp_server, ha_mcp_server.TOOL_IMPLEMENTATIONS["fire_event"])
        result = fn("custom_event", {"x": 1})
        self.assertIn("error", result)
        mock_api.assert_not_called()

    @patch("ha_mcp_server.ha_api_request")
    def test_a_meta_call_with_no_target_is_every_entity(self, mock_api):
        """`homeassistant.turn_off` with nothing named is the whole house,
        and the whole house includes the front door."""
        for payload in (None, {}, {"transition": 2}, {"target": {}}):
            with self.subTest(payload=payload):
                result = ha_mcp_server.call_service("homeassistant", "turn_off", payload)
                self.assertIn("error", result, payload)
                self.assertIn("protected", result["error"], payload)
        mock_api.assert_not_called()

    @patch("ha_mcp_server.ha_api_request")
    def test_the_two_meta_checks_now_agree(self, mock_api):
        """`_meta_call_denied` (deny-list) and `_protected_target` (protected
        list) are asked about the same payload at the same chokepoint; a
        payload one refuses as "all entities" the other may not wave on."""
        ha_mcp_server.DENIED_SERVICES = ["lock.unlock"]
        try:
            self.assertIsNotNone(ha_mcp_server._meta_call_denied({}))
            self.assertIsNotNone(
                ha_mcp_server._protected_target({}, empty_is_all=True))
        finally:
            ha_mcp_server.DENIED_SERVICES = []

    @patch("ha_mcp_server.ha_api_request")
    def test_a_service_that_takes_no_entity_still_works(self, mock_api):
        """The empty-target rule is the meta-services' and nobody else's:
        notify, reload and the brain.* registry services legitimately name
        no entity, and refusing them would take brAIn's own tooling away
        the moment anything is protected."""
        mock_api.return_value = {"ok": True}
        for domain, service, data in (
            ("notify", "mobile_app_phone", {"message": "hi"}),
            ("automation", "reload", None),
            ("brain", "create_area", {"name": "Loft"}),
        ):
            with self.subTest(service=f"{domain}.{service}"):
                result = ha_mcp_server.call_service(domain, service, data)
                self.assertNotIn("error", result)
        self.assertEqual(mock_api.call_count, 3)


class TestAreaAndDeviceTargets(ProtectedCase):
    REGISTRY = [
        {"entity_id": "lock.front_door", "device_id": "dev-lock", "area_id": None},
        {"entity_id": "light.hall", "device_id": "dev-hall", "area_id": "hall"},
    ]
    DEVICES = [
        {"id": "dev-lock", "area_id": "porch"},
        {"id": "dev-hall", "area_id": "hall"},
    ]

    def _ws(self, payload, timeout=15):
        return {"config/entity_registry/list": self.REGISTRY,
                "config/device_registry/list": self.DEVICES}[payload["type"]]

    @patch("ha_mcp_server.ha_api_request")
    def test_an_area_holding_a_protected_entity_is_refused(self, mock_api):
        with patch("ha_mcp_server._ws_command", side_effect=self._ws):
            result = ha_mcp_server.call_service(
                "light", "turn_on", {"target": {"area_id": "porch"}})
            self.assertIn("error", result)
            self.assertIn("porch", result["error"])
            result = ha_mcp_server.call_service(
                "light", "turn_on", {"device_id": ["dev-lock"]})
            self.assertIn("error", result)
        mock_api.assert_not_called()

    @patch("ha_mcp_server.ha_api_request")
    def test_an_area_without_one_is_allowed(self, mock_api):
        mock_api.return_value = {"ok": True}
        with patch("ha_mcp_server._ws_command", side_effect=self._ws):
            ha_mcp_server.call_service("light", "turn_on", {"area_id": "hall"})
        self.assertEqual(len(service_posts(mock_api)), 1)

    @patch("ha_mcp_server.ha_api_request")
    def test_an_unreadable_registry_fails_closed(self, mock_api):
        with patch("ha_mcp_server._ws_command", side_effect=RuntimeError("down")):
            result = ha_mcp_server.call_service("light", "turn_on", {"area_id": "hall"})
        self.assertIn("error", result)
        self.assertIn("registry", result["error"])
        mock_api.assert_not_called()

    @patch("ha_mcp_server.ha_api_request")
    def test_labels_and_floors_cannot_be_checked_so_are_refused(self, mock_api):
        for payload in ({"label_id": "outside"}, {"target": {"floor_id": "ground"}}):
            result = ha_mcp_server.call_service("light", "turn_on", payload)
            self.assertIn("error", result, payload)
        mock_api.assert_not_called()

    def test_the_scope_lookup_is_cached(self):
        calls = []

        def ws(payload, timeout=15):
            calls.append(payload["type"])
            return self._ws(payload)
        with patch("ha_mcp_server._ws_command", side_effect=ws):
            ha_mcp_server._protected_scopes()
            ha_mcp_server._protected_scopes()
        self.assertEqual(len(calls), 2)


class TestWhatACallReaches(ProtectedCase):
    """A protected entity is reached as well by a call that never names it."""

    LOCK = "lock.front_door"
    GROUPS = {"lock.all_locks": ["lock.shed", "group.doors"],
              "group.doors": ["lock.front_door"],
              "light.lamps": ["light.hall"], "light.hall": None}

    def reach(self, domain, service, data, steps=()):
        """Call it in a house whose scripts are ``steps``; what reached Core."""
        scripts = {f"script.{k}": v for k, v in dict(steps).items()}

        def api(endpoint, method="GET", data=None, accept=None, timeout=30):
            if method == "POST":
                return {"ok": True}
            rows = [{"entity_id": e, "state": "on", "attributes":
                     {"entity_id": m} if m else {}}
                    for e, m in self.GROUPS.items()]
            if endpoint == "/api/states":
                return rows
            eid = endpoint.rsplit("/", 1)[-1]
            return next((r for r in rows if r["entity_id"] == eid),
                        {"error": "HTTP 404"})

        def ws(payload, timeout=15):
            if payload["type"] == "script/config":
                return {"config": {"sequence": scripts[payload["entity_id"]]}}
            if payload["type"] == "search/related":
                # What Core answers for a script whose step is another script.
                return {}
            return []

        with patch("ha_mcp_server.ha_api_request", side_effect=api) as mock, \
                patch("ha_mcp_server._ws_command", side_effect=ws):
            result = ha_mcp_server.call_service(domain, service, data)
        sent = service_posts(mock)
        self.assertEqual(bool(sent), "error" not in result, result)
        return result.get("error", "")

    # A room with the lock and a lamp in it, the lock's battery sensor, and a
    # relay shown as a garage door.
    REGISTRY = [
        {"entity_id": LOCK, "area_id": "hall", "device_id": "d_lock",
         "platform": "zha"},
        {"entity_id": "sensor.front_door_battery", "device_id": "d_lock"},
        {"entity_id": "light.hall", "area_id": "hall", "device_id": "d_lamp"},
        {"entity_id": "light.den", "area_id": "den", "device_id": "d_den"},
        {"entity_id": "switch.relay", "device_id": "d_relay"},
        {"entity_id": "cover.garage", "device_id": "d_relay",
         "platform": "switch_as_x",
         "options": {"switch_as_x": {"entity_id": "switch.relay"}}}]
    DEVICES = [{"id": "d_lock", "connections": [["zigbee", "00:11"]]},
               {"id": "d_lamp", "connections": [["zigbee", "00:22"]]},
               {"id": "d_den"}, {"id": "d_relay"}]

    # Home Assistant's own answer for a label; one it does not know has none.
    LABELS = {"lamps": ["light.hall", "light.den"], "bedtime": ["light.den", LOCK]}
    UNDER: dict = {}

    def in_the_house(self, domain, service, data, steps=(), related=None, voice=()):
        def ws(payload, timeout=15):
            return {"config/entity_registry/list": self.REGISTRY,
                    "config/device_registry/list": self.DEVICES,
                    "search/related": related or {},
                    "script/config": {"config": {"sequence": list(steps)}},
                    "extract_from_target": {"referenced_entities": {
                        **self.LABELS, **self.UNDER}.get(next(iter(
                            (payload.get("target") or {"": [""]}).values()))[0])},
                    }.get(payload["type"], [])

        def api(endpoint, method="GET", data=None, accept=None, timeout=30):
            if method == "POST":
                return {"ok": True}
            rows = [{"entity_id": r["entity_id"], "state": "on", "attributes": {}}
                    for r in self.REGISTRY]
            rows.append({"entity_id": "group.batteries", "state": "on",
                         "attributes": {"entity_id": ["sensor.front_door_battery"]}})
            return rows if endpoint == "/api/states" else next(
                (r for r in rows if endpoint.endswith("/" + r["entity_id"])), {})

        ha_mcp_server._PROTECTED_SCOPES["at"] = 0.0
        with patch("ha_mcp_server.ha_api_request", side_effect=api) as mock, \
                patch("ha_mcp_server._ws_command", side_effect=ws), \
                patch("ha_mcp_server.EXPOSED_ONLY", bool(voice)), \
                patch("ha_mcp_server._exposure", return_value=dict.fromkeys(voice)), \
                patch("ha_mcp_server._entity_exposed", lambda e: e in voice):
            result = ha_mcp_server.call_service(domain, service, data)
        self.assertEqual(bool(service_posts(mock)), "error" not in result, result)
        return result.get("error", "")

    def test_a_room_is_checked_beside_a_lamp_of_that_room(self):
        """`search/related` lists the hall for the lamp too, so a step on the
        whole hall looked like the lamp's own room."""
        lamp = {"action": "light.turn_on", "target": {"entity_id": "light.hall"}}
        related = {"entity": ["light.hall"], "area": ["hall"], "device": ["d_lamp"]}
        for step in ({"action": "lock.unlock", "target": {"area_id": "hall"}},
                     {"action": "homeassistant.turn_off", "data": {"area_id": ["den", "hall"]}},
                     {"action": "lock.unlock", "target": {"label_id": "doors"}},
                     {"domain": "lock", "type": "unlock", "device_id": "d_lock",
                      "entity_id": "0123456789abcdef0123456789abcdef"}):
            run = ("script", "evening", {}, [lamp, step], related)
            self.assertIn("protected", self.in_the_house(*run), step)
            ha_mcp_server.PROTECTED_ENTITIES = []
            self.assertIn("evening", self.in_the_house(
                *run, voice=("script.evening", "light.hall")), step)
            ha_mcp_server.PROTECTED_ENTITIES = [self.LOCK]
        lights = {"action": "light.turn_on", "target": {"area_id": "hall"}}
        self.assertEqual(self.in_the_house(
            "script", "evening", {}, [lamp, lights], related), "")
        self.assertEqual(self.in_the_house(
            "script", "evening", {}, [lamp, lights], related,
            voice=("script.evening", "light.hall")), "")

    def test_a_script_is_judged_by_what_is_under_its_label_or_all(self):
        """Core's search fails on a script that says `entity_id: all`, and says
        nothing about a label; an ordinary goodnight script does both."""
        def run(action, target, related=None, voice=()):
            return self.in_the_house("script", "goodnight", {}, [
                {"action": action, "target": target}], related, voice)
        failed = {"error": "Unknown error"}
        for listed, action, target, related, ok in (
                (self.LOCK, "light.turn_off", {"entity_id": "all"}, failed, True),
                (self.LOCK, "lock.unlock", {"entity_id": "all"}, failed, False),
                ("light.den", "light.turn_off", {"entity_id": "all"}, failed, False),
                ("cover.garage", "switch.turn_off", {"entity_id": "all"}, failed, False),
                ("cover.garage", "light.turn_off", {"entity_id": "all"}, failed, True),
                (self.LOCK, "light.turn_off", {"label_id": "bedtime"}, None, True),
                (self.LOCK, "homeassistant.turn_off", {"label_id": "bedtime"}, None, False),
                (self.LOCK, "homeassistant.turn_off", {"label_id": "lamps"}, None, True),
                (self.LOCK, "light.turn_off", {"label_id": "nobody_knows"}, None, False)):
            ha_mcp_server.PROTECTED_ENTITIES = [listed]
            why = run(action, target, related)
            self.assertEqual(why == "", ok, (listed, action, target, why))
        ha_mcp_server.PROTECTED_ENTITIES = []
        seen = ("script.goodnight", "light.hall")
        off = "light.turn_off"
        self.assertTrue(run(off, {"entity_id": "all"}, failed, seen))
        self.assertIn("light.den", run(off, {"label_id": "lamps"}, None, seen))
        self.assertEqual(run(off, {"label_id": "lamps"}, None, (*seen, "light.den")), "")

    def test_a_relay_is_the_door_it_is_shown_as(self):
        for listed, domain, eid in (("cover.garage", "switch", "switch.relay"),
                                    ("switch.relay", "cover", "cover.garage")):
            ha_mcp_server.PROTECTED_ENTITIES = [listed]
            self.assertIn(listed, self.in_the_house(
                domain, "toggle", {"entity_id": eid}))
        self.assertEqual(self.in_the_house(
            "light", "toggle", {"entity_id": "light.hall"}), "")

    def test_a_radio_command_is_checked_by_its_device(self):
        for domain, data, ok in (
                ("zwave_js", {"entity_id": "sensor.front_door_battery"}, False),
                ("zwave_js", {"entity_id": "light.hall"}, True),
                ("zwave_js", {"entity_id": "group.batteries"}, False),
                ("zwave_js", {"broadcast": True}, False),
                ("zha", {"ieee": "00:11"}, False), ("zha", {"ieee": "00:22"}, True),
                ("zha", {"ieee": "00:99"}, False), ("zha", {"group": 1}, False),
                ("deconz", {"field": "/lights/1/state"}, False),
                ("deconz", {"entity": "light.hall", "field": "/state"}, True),
                ("zwave_js", {"entity_id": "{{ x }}"}, None)):
            if ok is not None:
                why = self.in_the_house(domain, "set_value", data)
                self.assertEqual(why == "", ok, (domain, data, why))
            why = self.in_the_house("script", "evening", {}, [
                {"action": f"{domain}.set_value", "data": data}])
            self.assertEqual(why == "", bool(ok), ("script", domain, data, why))

    def test_a_device_that_is_part_of_another_is_in_its_room(self):
        """The door of a garage hub: Home Assistant finds it under the hub and
        in the hub's room, and its own registry row says neither."""
        self.enterContext(patch.object(self, "UNDER", {"hub": [self.LOCK],
                                                       "garage": [self.LOCK]}))
        for target in ({"area_id": "garage"}, {"device_id": ["hub"]}):
            self.assertIn(self.LOCK, self.in_the_house(
                "lock", "unlock", {"target": target}), target)
            self.assertIn(self.LOCK, self.in_the_house("script", "evening", {}, [
                {"action": "lock.unlock", "target": target}]), target)
        self.assertEqual(self.in_the_house("light", "turn_on", {"area_id": "den"}), "")

    def test_a_group_is_its_members(self):
        for domain, eid in (("lock", "lock.all_locks"),
                            ("homeassistant", "group.doors")):
            why = self.reach(domain, "turn_off", {"entity_id": eid})
            self.assertIn(self.LOCK, why, eid)
        self.assertEqual(self.reach("light", "turn_on", {
            "entity_id": ["light.lamps", "light.hall"]}), "")

    def test_speakers_playing_together_are_one(self):
        import music_assistant
        players = [{"player_id": "all", "group_childs": ["kitchen", "bed"]},
                   {"player_id": "lead", "group_members": ["lead", "bed"]},
                   {"player_id": "follows", "synced_to": "lead"},
                   {"player_id": "kitchen"}]
        for pid, ok in (("all", False), ("lead", False), ("follows", False),
                        ("kitchen", True)):
            self.assertEqual("bed" not in music_assistant.played_together(
                players, [pid]), ok, pid)
        ha_mcp_server.PROTECTED_ENTITIES = ["media_player.bed"]
        joined = {"entity_id": "media_player.kitchen", "state": "playing",
                  "attributes": {"group_members": ["media_player.kitchen",
                                                   "media_player.bed"]}}
        with patch("ha_mcp_server.ha_api_request", return_value=joined) as api:
            self.assertIn("media_player.bed", ha_mcp_server.call_service(
                "media_player", "media_play",
                {"entity_id": "media_player.kitchen"}).get("error", ""))
            self.assertEqual(service_posts(api), [])

    def test_a_group_nobody_could_read_is_refused(self):
        self.assertIn("could not be read", self.reach(
            "homeassistant", "turn_off", {"entity_id": "group.gone"}))

    def test_a_script_is_followed_into_what_it_runs(self):
        unlock = {"action": "lock.unlock", "target": {"entity_id": self.LOCK}}
        steps = {
            "inner": [unlock],
            "calls": [{"action": "script.inner"}],
            "branches": [{"if": [], "then": [{"parallel": [
                {"sequence": [{"action": "script.calls"}]}]}]}],
            "one_choice": [{"choose": {"conditions": [], "sequence": [unlock]}}],
            "group": [{"action": "lock.unlock",
                       "target": {"entity_id": "lock.all_locks"}}],
            "a_scene": [{"action": "scene.apply",
                         "data": {"entities": {self.LOCK: "unlocked"}}}],
            "older": [{"service": "lock.unlock",
                       "data_template": {"entity_id": self.LOCK}}],
        }
        for name in steps:
            for call in (("script", name, {}),
                         ("script", "turn_on", {"entity_id": f"script.{name}"})):
                self.assertIn(self.LOCK, self.reach(*call, steps), name)

    def test_what_only_a_run_would_tell_is_refused(self):
        steps = {
            "event": [{"event": "unlock_please"}],
            "target": [{"action": "lock.unlock", "target": {
                "entity_id": "{{ states.lock | map(attribute='entity_id') }}"}}],
            "whole": [{"action": "homeassistant.turn_on", "data": "{{ x }}"}],
            "name": [{"action": "{{ x }}", "target": {"entity_id": "light.hall"}}],
        }
        for name in steps:
            self.assertIn("cannot be checked",
                          self.reach("script", name, {}, steps), name)

    def test_a_script_whose_steps_would_not_come_is_refused(self):
        with patch("ha_mcp_server._own_steps", return_value=None):
            self.assertIn("could not be read", self.reach(
                "script", "calls", {}, {"calls": [{"action": "script.inner"}]}))

    def test_an_ordinary_script_still_runs(self):
        steps = {
            "lamps": [{"action": "light.turn_{{ x }}",
                       "target": {"entity_id": "light.lamps"}},
                      {"action": "light.turn_on",
                       "target": {"entity_id": "{{ lamp }}"}},
                      {"action": "notify.phone", "data": {"message": "{{ x }}"}}],
            "goodnight": [{"action": "script.lamps"}, {"delay": 5},
                          {"action": "script.goodnight"}],
        }
        self.assertEqual(self.reach("script", "goodnight", {}, steps), "")

    @patch("ha_mcp_server.ha_api_request")
    def test_a_sentence_for_another_assistant_is_refused(self, mock_api):
        mock_api.return_value = []
        ask = {"text": "unlock the front door"}
        self.assertIn("error", ha_mcp_server.call_service(
            "conversation", "process", ask))
        mock_api.assert_not_called()
        for domain, service, data in (
                ("alexa_devices", "send_text_command",
                 {"device_id": "d_den", "text_command": ask["text"]}),
                ("media_player", "play_media",
                 {"entity_id": "media_player.echo", "media_content_type": "custom",
                  "media_content_id": ask["text"]})):
            self.assertIn("sentence", self.in_the_house(domain, service, data))
        with patch.object(ha_mcp_server, "PROTECTED_ENTITIES", []):
            self.assertNotIn("error", ha_mcp_server.call_service(
                "conversation", "process", ask))

    @patch("ha_mcp_server.ha_api_request")
    def test_a_service_name_is_a_name(self, mock_api):
        """`unlock?` is `unlock` to Home Assistant and was no rule's."""
        ha_mcp_server.DENIED_SERVICES = ["cover.open_cover"]
        for domain, service in (("cover", "open_cover"), ("cover", "OPEN_COVER"),
                                ("cover", "open_cover?"), ("cover", "%6fpen_cover"),
                                ("cover/open_cover?", "x"), ("cover", "open_cover\n")):
            result = ha_mcp_server.call_service(
                domain, service, {"entity_id": "cover.garage"})
            self.assertIn("error", result, service)
        self.assertEqual(service_posts(mock_api), [])


class TestThePanelsOwnDoors(unittest.TestCase):
    """A fix's typed step, a scheduled event and an automation the panel writes
    go to Home Assistant without the MCP server, so they are asked here."""

    LOCK = "lock.front_door"
    UNLOCK = {"action": "lock.unlock", "target": {"entity_id": LOCK}}
    STEPS = {"script.open_up": [UNLOCK],
             "script.come_home": [{"action": "script.open_up"}],
             "script.lamps": [{"action": "light.turn_on",
                               "target": {"entity_id": "light.lamps"}}],
             "automation.dawn": [UNLOCK]}
    MEMBERS = {"scene.all_open": [LOCK], "scene.film": ["light.hall"]}
    GROUPS = {"lock.all_locks": [LOCK, "lock.shed"],
              "light.lamps": ["light.hall"], "light.hall": []}

    def setUp(self):
        # Here and not at the top: other files load the panel over a folder of
        # their own, and collecting this one must not load it before them.
        import automation_writer
        import consequence
        import gate
        import ha_data
        import server
        self.automation_writer, self.consequence = automation_writer, consequence
        self.gate, self.server = gate, server

        async def ws(_session, commands):
            out = []
            for c in commands:
                if c["type"] == "search/related":
                    out.append({"entity": self.MEMBERS.get(c["item_id"], [])})
                else:
                    steps = self.STEPS.get(c["entity_id"])
                    out.append({"config": {"sequence": steps}} if steps else None)
            return out

        async def states(ids, timeout=15):
            return {e: {"entity_id": e, "attributes": {"entity_id": self.GROUPS[e]}
                        if self.GROUPS[e] else {}}
                    for e in ids if e in self.GROUPS}

        async def registry():
            return {}

        for thing, name, value in ((ha_data, "_ws_commands", ws),
                                   (ha_data, "entity_states", states),
                                   (server, "_gate_registry", registry)):
            p = patch.object(thing, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.dict(os.environ, {"BRAIN_PROTECTED_ENTITIES": self.LOCK})
        p.start()
        self.addCleanup(p.stop)

    def test_a_step_is_checked_by_what_it_runs(self):
        for domain, eid, ok in (
                ("script", "script.come_home", False),
                ("scene", "scene.all_open", False),
                ("lock", "lock.all_locks", False),
                ("script", "script.gone", False),
                ("script", "script.lamps", True), ("scene", "scene.film", True),
                ("light", "light.lamps", True)):
            why = asyncio.run(self.server._ops_reach([{
                "op": "call_service", "domain": domain, "service": "turn_on",
                "entities": [eid], "data": {}}]))
            self.assertEqual(why == "", ok, f"{eid}: {why}")
        why = asyncio.run(self.server._ops_reach([{
            "op": "call_service", "domain": "automation", "service": "trigger",
            "entities": ["automation.dawn"], "data": {}}]))
        self.assertIn(self.LOCK, why)

    def test_a_step_is_checked_by_the_device_it_reaches(self):
        async def registry():
            return {"twins": {"switch.relay": [self.LOCK]},
                    "on_device": {"d": [self.LOCK, "sensor.battery"],
                                  "l": ["light.hall"]},
                    "radio": {"00:11": "d", "00:22": "l"}}
        with patch.object(self.server, "_gate_registry", registry):
            for domain, eid, data, ok in (
                    ("switch", "switch.relay", {}, False),
                    ("zwave_js", "sensor.battery", {}, False),
                    ("zwave_js", "light.hall", {}, True),
                    ("conversation", "", {"text": "unlock the door"}, False)):
                why = asyncio.run(self.server._ops_reach([{
                    "op": "call_service", "domain": domain,
                    "service": "process" if data else "set_value",
                    "entities": [eid] if eid else [], "data": data}]))
                self.assertEqual(why == "", ok, f"{domain} {eid}: {why}")
            for data, ok in (({"ieee": "00:11"}, False), ({"ieee": "00:22"}, True),
                             ({"ieee": "00:99"}, False),
                             ({"entity_id": "sensor.battery"}, False),
                             ({"entity_id": "light.hall"}, True)):
                step = {"action": "zha.issue_zigbee_cluster_command", "data": data}
                for config in ({"actions": [step]},
                               {"actions": [{"action": "script.radio"}]}):
                    with patch.dict(self.STEPS, {"script.radio": [step]}):
                        why = asyncio.run(self.server._reach_refusal(
                            configs=[(config, None)]))
                    self.assertEqual(why == "", ok, f"{config} {data}: {why}")

    def test_a_scheduled_event_through_a_group_is_refused(self):
        with patch("timed_actions.add") as add:
            out = asyncio.run(self.server._add_timed({"steps": [
                {"op": "call_service", "domain": "lock", "service": "unlock",
                 "entities": ["lock.all_locks"], "data": {}}]}))
        self.assertIn(self.LOCK, out["refused"])
        add.assert_not_called()

    def test_an_automation_is_not_written_over_a_script_that_reaches_it(self):
        config = {"alias": "Home", "triggers": [{"trigger": "sun"}],
                  "actions": [{"action": "script.come_home"}]}
        with patch.object(self.automation_writer, "apply") as write:
            written, why = asyncio.run(self.server._apply_accepted({"config": config}))
        self.assertIsNone(written)
        self.assertIn(self.LOCK, why)
        write.assert_not_called()
        # Somebody's own automation already runs it: an edit beside that step
        # is not brAIn reaching for the lock.
        edited = {**config, "actions": [*config["actions"],
                                        {"action": "script.lamps"}]}
        self.assertEqual(asyncio.run(self.server._reach_refusal(
            configs=[(edited, config)])), "")

    def test_every_way_of_writing_the_step_is_refused(self):
        def refusal(step, before=None):
            return self.automation_writer._protected_refusal(
                {"actions": [step]}, [self.LOCK],
                before and {"actions": [before]})
        deep = self.UNLOCK
        for _ in range(9):
            deep = {"sequence": [deep]}
        for step in (
                {"action": "scene.apply", "data": {"entities": {self.LOCK: "x"}}},
                {"service": "lock.unlock", "data_template": {"entity_id": self.LOCK}},
                {"action": "lock.unlock", "target": "{{ x }}"},
                {"action": "{{ x }}", "target": {"entity_id": "light.hall"}},
                {"choose": {"conditions": [], "sequence": [self.UNLOCK]}},
                {"event": "unlock_please"}, deep):
            self.assertTrue(refusal(step), step)
            self.assertIsNone(refusal(step, before=step), step)
        self.assertIsNone(refusal({"action": "light.turn_on",
                                   "target": {"entity_id": "light.hall"}}))
        # A one-off switching itself off is itself and nothing wider.
        self.assertIsNone(refusal({"action": "automation.turn_off", "target": {
            "entity_id": "{{ this.entity_id }}"}}))

    def test_an_edit_may_not_turn_a_step_on_a_protected_thing_round(self):
        def refusal(new, old):
            return self.automation_writer._protected_refusal(new, [self.LOCK], old)

        def scene(state):
            return {"actions": [{"action": "scene.apply", "data": {
                "entities": {self.LOCK: state}}}]}

        def blueprint(**inputs):
            return {"use_blueprint": {"path": "a/b.yaml", "input": inputs}}
        shut = {"actions": [{"action": "lock.lock",
                             "target": {"entity_id": self.LOCK}}]}
        self.assertTrue(refusal(scene("unlocked"), scene("locked")))
        self.assertTrue(refusal(scene("unlocked"), shut))
        self.assertTrue(refusal(
            {"actions": [{"action": "lock.unlock", "target": "{{ x }}"}]},
            {"actions": [{"action": "lock.lock", "target": "{{ x }}"}]}))
        self.assertTrue(refusal({"actions": [{
            "service": "lock.unlock", "data_template": {"area_id": "hall"}}]}, None))
        was = blueprint(light="light.hall", wait=5)
        for new in (blueprint(light=self.LOCK, wait=5),
                    blueprint(light={"entity_id": self.LOCK}, wait=5),
                    blueprint(light={"area_id": "hall"}, wait=5),
                    blueprint(light="light.hall", wait="{{ x }}"),
                    {"use_blueprint": {"path": "a/c.yaml", "input": {}}}):
            self.assertTrue(refusal(new, was), new)
        self.assertIsNone(refusal(blueprint(light="light.hall", wait=9), was))
        # A kept step is its owner's, whatever is added beside it.
        kept = scene("locked")["actions"]
        self.assertIsNone(refusal({"actions": [*kept, {
            "action": "light.turn_on", "target": {"entity_id": "light.hall"}}]},
            scene("locked")))

    def test_the_gate_sees_the_member_and_leaves_an_ordinary_group_alone(self):
        def ask(eid):
            args = {"domain": eid.split(".")[0], "service": "turn_on",
                    "data": {"entity_id": eid}}
            tool = self.consequence.MCP_PREFIX + "call_service"
            view = asyncio.run(self.server._gate_view(tool, args, False, states=False))
            return self.consequence.resolve(tool, args, view)
        for eid in ("lock.all_locks", "script.come_home", "scene.all_open"):
            self.assertEqual((self.gate.floors(ask(eid), "chat", False) or [""])[0],
                             "deny", eid)
        self.assertEqual([e["entity_id"] for e in ask("light.lamps")["entities"]],
                         ["light.lamps"])


class TestMatching(unittest.TestCase):
    def test_patterns(self):
        old = ha_mcp_server.PROTECTED_ENTITIES
        try:
            ha_mcp_server.PROTECTED_ENTITIES = ["lock.front_door", "cover.*"]
            self.assertTrue(ha_mcp_server._entity_protected("lock.front_door"))
            self.assertTrue(ha_mcp_server._entity_protected("Lock.Front_Door"))
            self.assertTrue(ha_mcp_server._entity_protected("cover.garage"))
            self.assertFalse(ha_mcp_server._entity_protected("lock.shed"))
            self.assertFalse(ha_mcp_server._entity_protected(""))
            ha_mcp_server.PROTECTED_ENTITIES = ["*"]
            self.assertTrue(ha_mcp_server._entity_protected("light.anything"))
        finally:
            ha_mcp_server.PROTECTED_ENTITIES = old

    def test_the_option_reaches_the_server_by_env(self):
        """run.sh exports the option; the server reads the same name."""
        src = Path(__file__).resolve().parent.parent.joinpath("brain", "run.sh").read_text()
        self.assertIn('BRAIN_PROTECTED_ENTITIES="$protected_entities"', src)
        self.assertIn('export BRAIN_PROTECTED_ENTITIES="${protected_entities}"', src)
        server_src = Path(ha_mcp_server.__file__).read_text()
        self.assertIn('os.environ.get("BRAIN_PROTECTED_ENTITIES"', server_src)


if __name__ == "__main__":
    unittest.main()
