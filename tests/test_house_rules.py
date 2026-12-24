#!/usr/bin/env python3
"""House rules: compiled once, matched in code, and only ever tighter.

The matcher is pure and driven directly; the panel half is driven through
`/api/gate` and `/api/house-rules` with the model stubbed at
`engine.run_claude`, recording every call, because "a rule that matches
turns allow into deny without a model" is a claim about which runs happen.
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "brain" / "panel"))
sys.path.insert(0, str(BASE_DIR / "tests"))

import consequence  # noqa: E402
import engine  # noqa: E402
import gate  # noqa: E402
import house_rules  # noqa: E402

from test_action_gate import PFX, GateCase  # noqa: E402

GARAGE = {"understood": True, "domains": ["cover"], "areas": ["garage"],
          "services": ["open_cover"], "after": "22:00", "before": "06:00",
          "verdict": "deny", "why": "no garage after ten"}
HEAT = {"understood": True, "domains": ["climate"], "ceiling_key": "temperature",
        "ceiling": 23, "verdict": "deny", "why": "never above 23"}


def cons(entities, calls):
    return {"entities": [{"entity_id": e, "domain": e.split(".")[0],
                          "area": area} for e, area in entities],
            "calls": calls}


class TestCompiledIsReadInCode(unittest.TestCase):
    def test_what_cannot_be_checked_is_no_rule(self):
        cases = [
            ({**GARAGE, "understood": False}, "could not turn"),
            ({**GARAGE, "verdict": "allow"}, "ask or refuse"),
            ({**GARAGE, "domains": [], "areas": []}, "what it is about"),
            ({**GARAGE, "after": "late"}, "not a time"),
            ({**HEAT, "ceiling_key": "vibes"}, "cannot check"),
            ({**GARAGE, "entities": ["not an id"]}, "not a domain"),
        ]
        for raw, why in cases:
            matcher, error = house_rules.clean_compiled(raw)
            self.assertIsNone(matcher, raw)
            self.assertIn(why, error)

    def test_a_good_rule_compiles(self):
        matcher, error = house_rules.clean_compiled(GARAGE)
        self.assertEqual(error, "")
        self.assertEqual(matcher["areas"], ["garage"])


class TestTheMatcher(unittest.TestCase):
    def rules(self, *raws):
        return [{"text": r["why"], "compiled": house_rules.clean_compiled(r)[0]}
                for r in raws]

    def test_a_window_across_midnight(self):
        rules = self.rules(GARAGE)
        call = cons([("cover.garage_door", "Garage")],
                    [{"domain": "cover", "service": "open_cover", "data": {}}])
        self.assertEqual(house_rules.check(call, rules, 23 * 60)[0], "deny")
        self.assertEqual(house_rules.check(call, rules, 3 * 60)[0], "deny")
        self.assertIsNone(house_rules.check(call, rules, 12 * 60))
        close = cons([("cover.garage_door", "Garage")],
                     [{"domain": "cover", "service": "close_cover", "data": {}}])
        self.assertIsNone(house_rules.check(close, rules, 23 * 60),
                          "closing the garage is not what the rule forbids")

    def test_a_ceiling_matches_only_when_it_is_broken(self):
        rules = self.rules(HEAT)
        ok = cons([("climate.hall", "Hall")], [{"domain": "climate",
                   "service": "set_temperature", "data": {"temperature": 21}}])
        hot = cons([("climate.hall", "Hall")], [{"domain": "climate",
                    "service": "set_temperature", "data": {"temperature": 25}}])
        self.assertIsNone(house_rules.check(ok, rules, 600))
        self.assertEqual(house_rules.check(hot, rules, 600)[0], "deny")

    def test_tighten_never_loosens(self):
        deny, ask = ("deny", "r"), ("ask", "r")
        self.assertEqual(house_rules.tighten("allow", ask), ("ask", True))
        self.assertEqual(house_rules.tighten("allow", deny), ("deny", True))
        self.assertEqual(house_rules.tighten("deny", ask), ("deny", False))
        self.assertEqual(house_rules.tighten("ask", None), ("ask", False))
        self.assertEqual(house_rules.tighten("ask", ask), ("ask", False))


class TestTheSameActSpelledAnotherWay(unittest.TestCase):
    """A rule is about what happens to the house, not which service does it."""

    VIEW = consequence.View(
        entity_area={"climate.hall": "hall", "climate.bath": "bath",
                     "cover.garage": "garage", "light.kid": "kids",
                     "lock.front": "hall"},
        area_names={"hall": "Hall", "bath": "Bath", "garage": "Garage",
                    "kids": "Kid's Room"},
        area_entities={"garage": ["cover.garage"], "hall": ["climate.hall"]})
    HEATING = {**HEAT, "services": ["set_temperature"]}
    OPENING = {**GARAGE, "after": "", "before": ""}
    LATE = {"understood": True, "areas": ["garage"], "after": "22:00",
            "before": "06:00", "verdict": "deny", "why": "garage at night"}

    def said(self, rule, domain, service, data, minute=600, view=None):
        return self.tool(rule, "call_service", {
            "domain": domain, "service": service, "data": data}, minute, view)

    def tool(self, rule, name, args, minute=600, view=None):
        out = house_rules.check(
            consequence.resolve(PFX + name, args, view or self.VIEW),
            [{"text": rule["why"],
              "compiled": house_rules.clean_compiled(rule)[0]}], minute)
        return out and out[0]

    def test_a_ceiling(self):
        hall = {"entity_id": "climate.hall"}
        for data, want in (({"temperature": "28"}, "deny"),
                           ({"temperature": "21"}, None),
                           ({"target_temp_low": 26, "target_temp_high": 28}, "deny"),
                           ({"target_temp_low": 20, "target_temp_high": 26}, "ask"),
                           ({"target_temp_low": 19, "target_temp_high": 22}, None),
                           ({"temperature": "{{ t }}"}, "ask")):
            self.assertEqual(self.said(self.HEATING, "climate", "set_temperature",
                                       {**hall, **data}), want, data)
        scene = {"climate.hall": {"state": "heat", "temperature": 20},
                 "climate.bath": {"state": "heat", "temperature": 28}}
        self.assertEqual(self.said(self.HEATING, "scene", "apply",
                                   {"entities": scene}), "deny")
        self.assertIsNone(self.said({**self.HEATING, "areas": ["hall"]},
                                    "scene", "apply", {"entities": scene}))
        dim = {"understood": True, "domains": ["light"], "verdict": "deny",
               "ceiling_key": "brightness_pct", "ceiling": 40, "why": "dim"}
        self.assertEqual(self.said(dim, "light", "turn_on", {
            "entity_id": "light.kid", "brightness": 255}), "deny")
        self.assertIsNone(self.said(dim, "light", "turn_on", {
            "entity_id": "light.kid", "brightness": 100}))
        # A step up says no level, so only its owner can say.
        for step, want in ((20, "ask"), (-20, None)):
            self.assertEqual(self.said(dim, "light", "turn_on", {
                "entity_id": "light.kid", "brightness_step_pct": step}), want)
        loud = {"understood": True, "domains": ["media_player"], "why": "quiet",
                "verdict": "deny", "ceiling_key": "volume_level", "ceiling": 0.3}
        for service, want in (("volume_up", "ask"), ("volume_down", None)):
            self.assertEqual(self.said(loud, "media_player", service, {
                "entity_id": "media_player.den"}), want)

    def test_opening_and_unlocking(self):
        for domain, service, data, want in (
                ("cover", "toggle", {}, "ask"),
                ("cover", "set_cover_position", {"position": 100}, "deny"),
                ("cover", "set_cover_position", {"position": 0}, None),
                ("cover", "close_cover", {}, None),
                ("cover", "Open_Cover", {}, "deny")):
            self.assertEqual(self.said(self.OPENING, domain, service, {
                "entity_id": "cover.garage", **data}), want, service)
        for state, want in (("open", "deny"), ("closed", None)):
            self.assertEqual(self.said(self.OPENING, "scene", "apply", {
                "entities": {"cover.garage": state}}), want)
        closing = {**self.OPENING, "services": ["close_cover"]}
        for position, want in ((0, "deny"), (30, "ask"), (100, None)):
            self.assertEqual(self.said(closing, "cover", "set_cover_position", {
                "entity_id": "cover.garage", "position": position}), want)
        # The garage's lamp is not its door, whatever the rule leaves out.
        view = consequence.View(**{**vars(self.VIEW), "entity_area": {
            "light.garage": "garage", "cover.garage": "garage"}})
        for eid, want in (("light.garage", None), ("cover.garage", "deny")):
            self.assertEqual(self.said({**self.OPENING, "domains": []},
                                       "homeassistant", "turn_on",
                                       {"entity_id": eid}, view=view), want)
        never = {"understood": True, "domains": ["lock"], "verdict": "deny",
                 "services": ["unlock"], "why": "never unlock"}
        self.assertEqual(self.said(never, "lock", "open",
                                   {"entity_id": "lock.front"}), "deny")
        self.assertIsNone(self.said(never, "lock", "lock",
                                    {"entity_id": "lock.front"}))

    def test_a_scheduled_step_is_asked_about_the_minute_it_runs(self):
        def later(minutes, service="open_cover"):
            return {"action": "start", "title": "x", "steps": [
                {"after_minutes": minutes, "domain": "cover",
                 "service": service, "entities": ["cover.garage"]}]}
        eight = 20 * 60
        self.assertEqual(self.tool(self.LATE, "timed_action", later(180), eight),
                         "deny")
        self.assertIsNone(self.tool(self.LATE, "timed_action", later(60), eight))
        self.assertEqual(self.tool(self.OPENING, "timed_action", later(5)), "deny")
        self.assertIsNone(self.tool(self.OPENING, "timed_action",
                                    later(5, "close_cover")))

    def test_a_target_nobody_could_work_out_is_a_question(self):
        night = 23 * 60
        for data in ({"entity_id": "all"}, {"label_id": "x"}, {"floor_id": "g"}):
            self.assertEqual(self.said(self.LATE, "cover", "close_cover", data,
                                       night), "ask", data)
            self.assertIsNone(self.said(self.OPENING, "light", "turn_off", data,
                                        night), "a light is not a garage door")
        self.assertIsNone(self.said(self.LATE, "climate", "turn_off",
                                    {"area_id": "hall"}, night))

    def test_a_room_is_the_same_room_with_its_apostrophe(self):
        rule = {"understood": True, "areas": ["kids room"], "verdict": "deny",
                "why": "leave the kids room"}
        self.assertEqual(self.said(rule, "light", "turn_on",
                                   {"entity_id": "light.kid"}), "deny")

    def test_what_a_script_does_is_its_steps(self):
        def night(service):
            view = consequence.View(**{**vars(self.VIEW),
                "members": {"script.night": ["cover.garage"]},
                "inner": [{"domain": "cover", "service": service,
                           "data": {"entity_id": "cover.garage"}}]})
            return self.said(self.OPENING, "script", "turn_on",
                             {"entity_id": "script.night"}, view=view)
        self.assertEqual(night("open_cover"), "deny")
        self.assertIsNone(night("close_cover"))


class RulesCase(GateCase):
    def setUp(self):
        super().setUp()
        self._hr_mods = {id(m): m for m in (house_rules,
                                            self.server.house_rules)}
        self._hr_old = {k: m.FILE for k, m in self._hr_mods.items()}
        for m in self._hr_mods.values():
            m.FILE = Path(self.tmp.name) / "house_rules.json"
        self._minute_old = self.server._local_minute
        self.minute = 23 * 60
        self.server._local_minute = lambda now=None: self.minute
        self.groups = {}

        async def states(ids, timeout=15):
            return {e: {"entity_id": e, "attributes": {
                "entity_id": self.groups[e]} if e in self.groups else {}}
                for e in ids}
        self._states_old = self.ha_data.entity_states
        self.ha_data.entity_states = states

    def tearDown(self):
        for k, m in self._hr_mods.items():
            m.FILE = self._hr_old[k]
        self.server._local_minute = self._minute_old
        self.ha_data.entity_states = self._states_old
        super().tearDown()

    def write(self, *raws):
        rows = [{"text": r["why"], "compiled": house_rules.clean_compiled(r)[0],
                 "error": ""} for r in raws]
        house_rules.save(rows, [r["why"] for r in raws])


class TestTheGateObeysTheRules(RulesCase):
    def test_a_deny_rule_refuses_what_the_fast_path_would_allow(self):
        async def registry():
            return {"entity_area": {"cover.door": "garage"},
                    "area_names": {"garage": "Garage"},
                    "area_entities": {}, "device_entities": {}}
        self.server._gate_registry = registry
        self.write(GARAGE)
        out = self.ask(PFX + "control_cover",
                       {"entity_id": "cover.door", "action": "open"},
                       ["open the garage"])
        self.assertEqual((out["decision"], out["path"]), ("deny", "house_rule"))
        self.assertIn("no garage after ten", out["reason"])
        self.assertEqual(self.model_calls, [])
        self.minute = 12 * 60
        gate._CACHE.clear()
        self.server.gate._CACHE.clear()
        out = self.ask(PFX + "control_cover",
                       {"entity_id": "cover.door", "action": "close"},
                       ["close the garage"])
        self.assertNotEqual(out["path"], "house_rule")

    def test_an_ask_rule_tightens_the_models_allow(self):
        self.write({**HEAT, "verdict": "ask", "ceiling": 19})
        out = self.ask(PFX + "control_climate",
                       {"entity_id": "climate.hall", "action": "set_temperature",
                        "temperature": 21}, ["make it warmer"])
        self.assertEqual(len(self.model_calls), 1)
        self.assertEqual((out["decision"], out["path"]), ("ask", "house_rule"))

    def test_a_rule_reaches_through_a_group_and_a_script(self):
        async def registry():
            return {"entity_area": {"cover.door": "garage", "light.x": "hall"},
                    "area_names": {"garage": "Garage", "hall": "Hall"},
                    "area_entities": {"garage": ["cover.door"]},
                    "device_entities": {"d1": ["cover.door"]}}

        async def ws(_session, commands):
            return [{"entity": []} if c["type"] == "search/related" else
                    {"config": {"sequence": [steps]}} for c in commands]
        self.server._gate_registry = registry
        self.ha_data._ws_commands = ws
        self.groups = {"cover.all": ["cover.inner"], "cover.inner": ["cover.door"]}
        self.write(GARAGE)
        steps = None
        opened = {"action": "cover.open_cover"}
        for step, want in (
                (None, "deny"),
                ({**opened, "target": {"entity_id": "cover.all"}}, "deny"),
                ({**opened, "target": {"area_id": "garage"}}, "deny"),
                ({"device_id": "d1", "domain": "cover", "type": "open",
                  "entity_id": "0123456789abcdef0123456789abcdef"}, "deny"),
                ({**opened, "target": {"entity_id": "{{ door }}"}}, "ask"),
                ({"action": "cover.close_cover",
                  "target": {"area_id": "garage"}}, "allow")):
            steps = step
            out = self.ask(PFX + "call_service", {
                "domain": "script" if step else "cover",
                "service": "turn_on" if step else "open_cover",
                "data": {"entity_id": "script.x" if step else "cover.all"}},
                ["do it"])
            self.assertEqual(out["decision"], want, (step, out))
            gate._CACHE.clear()
            self.server.gate._CACHE.clear()

    def test_rules_nobody_could_check_are_a_question(self):
        """Home Assistant not answering for its rooms, or a rules file that
        will not read, let every rule about a room through."""
        call = (PFX + "control_cover", {"entity_id": "cover.door",
                                        "action": "open"}, ["open it"])
        self.write(GARAGE)
        known = self.server._gate_registry

        async def unread():
            return None
        self.server._gate_registry = unread
        out = self.ask(*call)
        self.assertEqual((out["decision"], out["path"]), ("ask", "house_rule"))
        self.server._gate_registry = known
        self.assertEqual(self.ask(*call)["decision"], "allow",
                         "it was remembered")
        gate._CACHE.clear()
        self.server.gate._CACHE.clear()
        self.server.house_rules.FILE.write_text("{")
        out = self.ask(*call)
        self.assertEqual((out["decision"], out["path"]), ("ask", "house_rule"))
        self.assertIn("could not read", out["reason"])

    def test_a_rule_cannot_loosen_a_floor(self):
        os.environ["BRAIN_PROTECTED_ENTITIES"] = "climate.hall"
        self.write({**HEAT, "verdict": "ask"})
        out = self.ask(PFX + "control_climate",
                       {"entity_id": "climate.hall", "action": "set_temperature",
                        "temperature": 30}, ["heat"])
        self.assertEqual((out["decision"], out["path"]), ("deny", "floor"))


class TestSavingCompilesOnlyWhatChanged(RulesCase):
    def setUp(self):
        super().setUp()
        self.compiles = []

        def model(prompt, system, *a, **k):
            if k.get("job") != "house_rules":
                return {"ok": True, "text": "OK", "error": "", "meta": {}}
            self.compiles.append(prompt)
            text = json.loads(prompt.split("\n", 1)[1])
            data = (GARAGE if "garage" in text else
                    {"understood": False, "verdict": "deny"})
            return {"ok": True, "text": "", "error": "", "meta": {},
                    "data": data}

        engine.run_claude = model
        # A save is a person's, through the sidebar.
        ingress = patch.object(self.server.ownership, "from_ingress",
                               lambda request: True)
        ingress.start()
        self.addCleanup(ingress.stop)

    def save(self, rules):
        async def body(client):
            res = await client.post("/api/house-rules", json={"rules": rules})
            return res.status, await res.json()
        return self.drive(body)

    def test_a_shell_on_loopback_may_not_save_any(self):
        async def body(client):
            res = await client.post("/api/house-rules",
                                    json={"rules": ["no garage after ten"]})
            return res.status
        rules = self.server.house_rules
        with patch.object(self.server.ownership, "from_ingress",
                          lambda request: False):
            self.assertEqual(self.drive(body), 403)
            self.assertEqual(rules.load()["rules"], [], "from nothing")
            self.write({**HEAT, "why": "never above 23"})
            self.assertEqual(self.drive(body), 403)
        self.assertEqual([r["text"] for r in rules.load()["rules"]],
                         ["never above 23"])
        self.assertEqual(self.compiles, [], "refused before any run")

    def test_each_rule_is_compiled_once_and_a_miss_is_said(self):
        status, data = self.save(["no garage after ten",
                                  "be nice to the cat"])
        self.assertEqual(status, 200)
        self.assertEqual(len(self.compiles), 2)
        by = {r["text"]: r for r in data["rules"]}
        self.assertTrue(by["no garage after ten"]["compiled"])
        self.assertIsNone(by["be nice to the cat"]["compiled"])
        self.assertIn("could not turn", by["be nice to the cat"]["error"])
        status, _data = self.save(["no garage after ten", "be nice to the cat"])
        self.assertEqual(len(self.compiles), 3,
                         "only the rule that did not compile is asked again")

    def test_too_many_rules_is_refused(self):
        async def body(client):
            res = await client.post("/api/house-rules",
                                    json={"rules": [f"rule {i}"
                                                    for i in range(11)]})
            return res.status
        self.assertEqual(self.drive(body), 400)


if __name__ == "__main__":
    unittest.main()
