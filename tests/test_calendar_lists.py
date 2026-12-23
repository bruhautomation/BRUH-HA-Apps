"""Voice reaches only the calendars and to-do lists exposed to it."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain" / "ha-mcp-server"))

import ha_mcp_server as mcp  # noqa: E402

STATES = [
    {"entity_id": "calendar.family", "state": "off",
     "attributes": {"friendly_name": "Family", "supported_features": 1}},
    {"entity_id": "calendar.work", "state": "off",
     "attributes": {"friendly_name": "Work", "supported_features": 1}},
    {"entity_id": "todo.shopping", "state": "1",
     "attributes": {"friendly_name": "Shopping", "supported_features": 7}},
    {"entity_id": "todo.private", "state": "1",
     "attributes": {"friendly_name": "Private", "supported_features": 7}},
]


class TestVoiceCalendarsAndLists(unittest.TestCase):
    def setUp(self):
        self.read, self.written = [], []

        def ws(payload, timeout=15):
            ids = payload["target"]["entity_id"]
            self.read.append(ids)
            return {"response": {i: {"events": [], "items": [
                {"summary": "milk", "uid": "u1", "status": "needs_action"}]} for i in ids}}

        exposed = {"calendar.family", "todo.shopping"}
        for name, value in (
                ("EXPOSED_ONLY", True), ("yolo_mode", lambda: False),
                ("_exposure", lambda: {"_exposed_set": exposed}),
                ("_entity_exposed", lambda eid: eid in exposed),
                ("_ws_command", ws),
                ("ha_api_request", lambda path, method="GET", data=None, **k:
                    STATES if path == "/api/states"
                    else self.written.append((path, data)) or [])):
            self.addCleanup(setattr, mcp, name, getattr(mcp, name))
            setattr(mcp, name, value)

    def call(self, tool, **args):
        return mcp.handle_tool_call(tool, args)

    def test_only_the_exposed_ones_are_read_or_named(self):
        self.assertEqual(self.call("calendar_events")["calendars"], ["Family"])
        self.assertEqual([x["list"] for x in self.call("todo_lists")["lists"]], ["Shopping"])
        for tool, args in (("calendar_events", {"calendar": "calendar.work"}),
                           ("todo_lists", {"name": "Private"})):
            self.assertIn("error", self.call(tool, **args))
        self.assertEqual(self.read, [["calendar.family"], ["todo.shopping"]])

    def test_only_the_exposed_ones_are_changed(self):
        self.assertIn("error", self.call("calendar_add", title="x", start="2026-01-02", calendar="Work"))
        self.assertIn("error", self.call("todo_edit", action="add", items=["x"], name="Private"))
        self.assertEqual(self.written, [])
        self.assertEqual(self.call("todo_edit", action="add", items=["eggs", "Milk"])["changed"], ["eggs"])
        changed = [data for path, data in self.written if "/services/" in path]
        self.assertEqual(changed, [{"entity_id": "todo.shopping", "item": "eggs"}])

    def test_a_blocked_service_is_not_read_round(self):
        self.addCleanup(setattr, mcp, "DENIED_SERVICES", mcp.DENIED_SERVICES)
        mcp.DENIED_SERVICES = type(mcp.DENIED_SERVICES)(["calendar.*"])
        self.assertIn("Blocked services", self.call("calendar_events")["error"])
        self.assertEqual(self.read, [])


if __name__ == "__main__":
    unittest.main()
