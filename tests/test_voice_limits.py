"""What a voice agent at the level Voice assistant can never see or do.

The exposure a person set in Home Assistant, the checks at the one door every
tool goes through, and the ways round them that were once open.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain" / "ha-mcp-server"))
sys.path.insert(0, str(ROOT / "brain" / "scripts"))

import brain_exposed  # noqa: E402
import ha_mcp_server as mcp  # noqa: E402


def row(entity_id, said=None, **more):
    options = {} if said is None else {"conversation": {"should_expose": said}}
    return {"entity_id": entity_id, "options": options, **more}


class TestWhatAPersonSwitchedOffStaysOff(unittest.TestCase):
    """`expose_entity/list` leaves out what is switched off, so "not named"
    and "never asked" look the same there. They are not the same answer."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.addCleanup(setattr, brain_exposed, "STORAGE_DIR", brain_exposed.STORAGE_DIR)
        brain_exposed.STORAGE_DIR = self.folder.name
        self.store = Path(self.folder.name) / "homeassistant.exposed_entities"

    def exposed(self, *asked, listed=(), rows=()):
        answers = {
            "homeassistant/expose_entity/list": {
                "exposed_entities": {e: {"conversation": True} for e in listed}},
            "homeassistant/expose_new_entities/get": {"expose_new": True},
            "config/entity_registry/list": list(rows)}
        snap = brain_exposed.index(brain_exposed.snapshot(lambda p: answers[p["type"]]))
        return [brain_exposed.is_exposed(e, snap) for e in asked]

    def test_an_entity_switched_off_is_hidden_and_an_untouched_one_is_not(self):
        rows = [row("cover.garage_door", False), row("light.hall", True), row("light.new")]
        self.assertEqual(
            self.exposed("cover.garage_door", "light.hall", "light.new",
                         listed=["light.hall"], rows=rows), [False, True, True])

    def test_a_script_is_exposed_only_when_a_person_said_so(self):
        rows = [row("script.open_gate"), row("script.bedtime", True)]
        self.assertEqual(
            self.exposed("script.open_gate", "script.bedtime",
                         listed=["script.bedtime"], rows=rows), [False, True])

    def test_an_entity_with_no_registry_entry_is_read_from_the_store(self):
        self.store.write_text(json.dumps({"data": {"exposed_entities": {
            "cover.gate": {"assistants": {"conversation": {"should_expose": False}}},
            "light.shed": {"assistants": {"conversation": {"should_expose": True}}}}}}))
        # The store lags: the shed was switched off a moment ago, so the live
        # list no longer names it.
        self.assertEqual(self.exposed("cover.gate", "light.shed", "light.new"),
                         [False, False, True])

    def test_a_store_that_cannot_be_read_hides_what_nothing_vouches_for(self):
        self.store.write_text("{half a fi")
        self.assertEqual(
            self.exposed("cover.gate", "light.shed", "light.hall",
                         listed=["light.shed"], rows=[row("light.hall")]),
            [False, True, True])

    def test_only_a_whole_entity_id_is_one(self):
        self.assertEqual(self.exposed("light.x/../lock.front", "light.x%2f..", "light.a b"),
                         [False, False, False])


class VoiceCase(unittest.TestCase):
    """A voice agent over a stand-in Home Assistant: `self.sent` is every
    request that left, as (path or websocket type, data)."""
    EXPOSED = {"light.kitchen"}

    def setUp(self):
        self.sent = []
        for name, value in (
                ("EXPOSED_ONLY", True), ("yolo_mode", lambda: False),
                ("_exposure", lambda: brain_exposed.index(
                    {"expose_new": False, "exposed": sorted(self.EXPOSED), "hidden": []})),
                ("record_action", lambda *a, **k: None), ("_read_before", lambda *a: {}),
                ("_related", self.related),
                ("ha_api_request", self.api), ("ha_api_request_raw", self.api),
                ("_ws_command", self.ws)):
            self.addCleanup(setattr, mcp, name, getattr(mcp, name))
            setattr(mcp, name, value)

    def related(self, item, item_type=None):
        return {}

    def api(self, path, method="GET", data=None, **_):
        self.sent.append((path, data))
        return {}

    def ws(self, payload, timeout=15):
        self.sent.append((payload.get("type"), payload))
        return {"response": {}}

    def refused(self, tool, **args):
        self.sent.clear()
        answer = mcp.handle_tool_call(tool, args)
        self.assertIn("error", answer, (tool, args))
        self.assertEqual(self.sent, [], (tool, args))
        return answer["error"]


class TestATemplateNamesWhatItReads(VoiceCase):
    def test_reading_the_house_without_naming_it_is_refused(self):
        for template in (
                "{% for s in states %}{{ s.entity_id }}={{ s.state }}{% endfor %}",
                "{{ states('Lock.Front_Door') }}", "{{ states('lock' ~ '.front') }}",
                "{{ states('light.kitchen' ~ x) }}", "{{ states('light.kitchen' 'x') }}",
                "{% set f = states %}{{ f('LOCK.FRONT') }}", "{{ [states]|first }}",
                "{{ closest(states) }}", "{{ states.lock.front.state }}",
                "{{ states.lock|list }}", "{{ states['light.kitchen'] }}",
                "{{ ['lock' ~ '.front']|map('sta' ~ 'tes')|list }}",
                "{{ ['x']|select('is_st' ~ 'ate', 'on')|list }}",
                "{{ area_entities('hall') }}", "{% from 'tools.jinja' import everything %}",
                "{{ 'lock.front'|area_name }}",
                # Quotes that are no strings to Jinja: in the text, in a
                # comment, in a raw block, and inside another string.
                "It's {{ states|list }}, it's", "{# ' #}{{ states|list }}{# ' #}",
                "{% raw %}{{ '{% endraw %}{{ states|list }}{{ ' }}",
                "states('light.kitchen', ' {{ states|list }} ')",
                "{{ \"states('light.kitchen', '\" ~ states|list ~ \"')\" }}",
                "{% set f = \"states('light.kitchen',\" and states or \")\" %}{{ f.lock.front.state }}"):
            with self.subTest(template=template):
                self.refused("render_template", template=template)

    def test_an_exposed_entity_named_in_full_is_read(self):
        for template in ("{{ states('light.kitchen') }}", "{{ states(\"light.kitchen\", True) }}",
                         "{{ states.light.kitchen.state }}", "{{ now().hour + 1 }}",
                         "{{ state_attr('light.kitchen', 'device_id')|int(0) > 5 }}",
                         "{{ state_attr('light.kitchen', 'Next Alarm') }}",
                         "{{ is_state('light.kitchen', 'on') and 1.5 }}"):
            with self.subTest(template=template):
                self.sent.clear()
                mcp.handle_tool_call("render_template", {"template": template})
                self.assertEqual([p for p, _ in self.sent], ["/api/template"])


class TestAnEntityIdIsNeverAPath(VoiceCase):
    def test_a_path_behind_an_exposed_name_is_not_asked_for(self):
        """By the tools themselves: the exposure check has its own test, and
        hides these from this agent before a tool sees them."""
        mcp.EXPOSED_ONLY = False
        for entity in ("light.kitchen/../lock.front", "light.kitchen/../../config",
                       "light.kitchen%2F..%2Flock.front"):
            self.refused("get_entity_state", entity_id=entity)
            self.refused("get_camera_snapshot", entity_id=entity)
            self.refused("get_camera_snapshot", entity_id="camera." + entity)


class TestAServiceIsNeverAnAddress(VoiceCase):
    EXPOSED = {"script.bedtime", "lock.front"}

    def test_a_name_that_is_another_service_in_an_address_is_not_sent(self):
        """`open_gate?x` and `open%5Fgate` run open_gate, and no rule that
        reads the name would know it."""
        for service in ("open_gate?x=1", "open%5Fgate", "turn_on/../open_gate", "", "a b"):
            self.refused("call_service", domain="script", service=service,
                         data={"entity_id": "script.bedtime"})
        self.refused("send_notification", message="x", target="../script/open_gate")


class TestWhatIsPrintedStaysSmall(VoiceCase):
    def test_too_many_copies_are_refused_whichever_way_they_are_asked_for(self):
        for data in ({"copies": 40}, {"settings": {"copies": 40}}, {"copies": "nan"},
                     {"copies": "forty"}):
            for service, name in (("print_part", "part"), ("print_file", "file")):
                self.refused("call_service", domain="bruh_bambu", service=service,
                             data={name: "hook", **data}, return_response=True)
            self.refused("bambu_design", action="print", part="hook", **data)
        for service, name in (("print_text", "text"), ("print_template", "template")):
            self.refused("call_service", domain="bruh_print", service=service,
                         data={name: "x", "copies": 200}, return_response=True)
        self.refused("print_label", text="x", copies=200)

    def test_a_design_script_is_never_handed_over_by_voice(self):
        self.refused("bambu_design", action="add", script="NAME = 'x'")
        self.refused("call_service", domain="bruh_bambu", service="add_part",
                     data={"script": "NAME = 'x'"}, return_response=True)

    def test_a_few_are_sent(self):
        mcp.handle_tool_call("bambu_design", {
            "action": "print", "part": "hook", "settings": {"copies": 3, "walls": 4}})
        self.assertEqual(self.sent[-1][1]["service_data"],
                         {"part": "hook", "copies": 3, "settings": {"walls": 4}})
        mcp.handle_tool_call("print_label", {"text": "x", "copies": 10})
        self.assertEqual(self.sent[-1][1]["service_data"], {"text": "x", "copies": 10})


class TestAShowsEndSceneIsAskedAboutAsAScene(VoiceCase):
    EXPOSED = {"scene.good_night", "scene.calm"}

    def related(self, item, item_type=None):
        return {"entity": ["lock.front"]} if item == "scene.good_night" else {
            "entity": ["scene.calm"]}

    def api(self, path, method="GET", data=None, **_):
        """Looking up what a member is sends nothing to the house."""
        return {} if method == "GET" else super().api(path, method, data)

    def ends(self, scene):
        return (("bright_show", {"action": "stop", "scene": scene}),
                ("bright_show", {"action": "party", "scene": scene}),
                ("call_service", {"domain": "bright", "service": "stop_show",
                                  "data": {"scene": scene.upper()}, "return_response": True}))

    def test_a_scene_that_reaches_a_hidden_lock_ends_no_show(self):
        for tool, args in self.ends("scene.good_night"):
            self.assertIn("lock.front", self.refused(tool, **args))

    def test_nor_one_that_reaches_a_protected_lock_on_any_channel(self):
        mcp.EXPOSED_ONLY = False
        self.addCleanup(setattr, mcp, "PROTECTED_ENTITIES", mcp.PROTECTED_ENTITIES)
        mcp.PROTECTED_ENTITIES = ["lock.front"]
        for tool, args in self.ends("scene.good_night"):
            self.refused(tool, **args)

    def test_a_harmless_scene_ends_the_show(self):
        for tool, args in self.ends("scene.calm"):
            self.sent.clear()
            mcp.handle_tool_call(tool, args)
            self.assertEqual([p for p, _ in self.sent], ["call_service"], (tool, args))


if __name__ == "__main__":
    unittest.main()
