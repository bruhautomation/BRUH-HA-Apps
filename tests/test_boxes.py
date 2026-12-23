"""Boxes: what must never lose a household's list.

Undo puts back exactly what was there, a refused change leaves nothing half
done, an import can be repeated and taken back, a newer database is not
opened by an older app, and voice never deletes a box.
"""
import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "brain", "ha-mcp-server"))
import ha_mcp_server  # noqa: E402

PANEL = os.path.join(BASE, "boxes", "panel")


def load(*names):
    """The panel's modules, without leaving their short names in sys.modules
    for another add-on's test to pick up."""
    before = {n: sys.modules.pop(n, None) for n in names}
    out = []
    for name in names:
        spec = importlib.util.spec_from_file_location(name, os.path.join(PANEL, f"{name}.py"))
        sys.modules[name] = module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        out.append(module)
    for name, module in before.items():
        sys.modules.pop(name, None)
        if module is not None:
            sys.modules[name] = module
    return out


_, store_mod, importer = load("dates", "store", "importer")


def rows(store):
    return ({b["id"]: {**b, "updated_at": ""} for b in store.boxes()},
            {lb["id"]: lb for lb in store.labels()})


class TestBoxes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "boxes.db")
        self.store = store_mod.Store(self.path)
        self.addCleanup(self.store.close)
        for text, day in (("Shed", "2026-03-01"), ("Fence", "2026-03-01"), ("Paint", None)):
            self.store.act("add", {"text": text, "date": day, "label": "Yard", "steps": ["a", "b"]})

    def ids(self):
        return [b["id"] for b in self.store.boxes()]

    def test_a_database_from_before_0_2_0_keeps_every_box_and_its_undo(self):
        self.store.act("update", {"box": "Shed", "text": "Big shed"})
        for row in self.store._db.execute("SELECT id, changes FROM journal").fetchall():
            old = json.loads(row["changes"])
            for change in old:
                for side in ("before", "after"):
                    (change[side] or {}).pop("person", None)
            self.store._db.execute("UPDATE journal SET changes=? WHERE id=?", (json.dumps(old), row["id"]))
        self.store._db.execute("ALTER TABLE boxes DROP COLUMN person")
        self.store.close()
        self.store = store_mod.Store(self.path)
        self.addCleanup(self.store.close)
        self.assertEqual({"Big shed", "Fence", "Paint"}, {b["text"] for b in self.store.boxes()})
        self.store.act("undo", {})
        self.assertIn("Shed", {b["text"] for b in self.store.boxes()})

    def test_undo_and_redo_restore_every_change_exactly(self):
        changes = [
            ("update", {"box": "Shed", "text": "Big shed", "cost": 12.5, "label": "Home"}),
            ("update", {"box": "Fence", "repeat": {"every": 1, "unit": "month"}}),
            ("complete", {"box": "Fence"}),
            ("many", {"ids": self.ids(), "set": {"date": "2026-05-05", "label": "Home", "person": "Sam"}}),
            ("many", {"ids": self.ids(), "do": "complete"}),
            ("progress", {"box": "Paint", "progress": 40}),
            ("pin", {"box": "Paint", "pinned": False}),
            ("step", {"box": "Paint", "step": "a"}),
            ("move", {"box": "Paint", "date": "2026-03-01", "first": True}),
            ("save_labels", {"labels": [{"name": "Only", "color": "teal"}]}),
            ("delete", {"box": "Big shed"}),
            ("many", {"ids": self.ids(), "do": "delete"}),
        ]
        states = [rows(self.store)]
        for action, data in changes:
            self.store.act(action, data)
            states.append(rows(self.store))
        for state in reversed(states[:-1]):
            self.store.act("undo")
            self.assertEqual(rows(self.store), state)
        for state in states[1:]:
            self.store.act("redo")
            self.assertEqual(rows(self.store), state)

    def test_a_refused_change_leaves_nothing_behind(self):
        before = rows(self.store), self.store.rev()
        for action, data in (
                ("update", {"box": "Shed", "text": "New", "progress": 400}),
                ("save_labels", {"labels": [{"name": "A", "color": "teal"}, {"name": "a", "color": "teal"}]}),
                ("delete", {"box": "a box nobody has"})):
            with self.subTest(action=action), self.assertRaises(store_mod.BoxError):
                self.store.act(action, data)
        self.assertEqual((rows(self.store), self.store.rev()), before)

    def test_a_toasts_undo_never_takes_back_a_later_change(self):
        mine = self.store.act("delete", {"box": "Shed"})["entry"]
        self.store.act("delete", {"box": "Paint"})
        with self.assertRaises(store_mod.BoxError):
            self.store.act("undo", {"entry": mine})
        self.assertEqual(len(self.store.boxes()), 1)

    def test_an_export_comes_back_whole_and_twice_changes_nothing(self):
        want = rows(self.store)[0]
        parsed = importer.read(importer.to_json(self.store.state()))
        self.store.act("import", parsed)
        self.assertEqual(rows(self.store)[0], want)
        self.store.act("import", {**importer.read("name\nOther"), "replace": True})
        self.assertEqual(len(self.store.boxes()), 1)
        self.store.act("undo")
        self.assertEqual(rows(self.store)[0], want)

    def test_an_id_from_a_file_is_never_markup_and_stays_the_same_id(self):
        file = json.dumps([{"id": '"><img src=x onerror=alert(1)>', "name": "From a file"}])
        (first,), (again,) = importer.read(file)["boxes"], importer.read(file)["boxes"]
        self.assertRegex(first["id"], r"^[\w.:-]+$")
        self.assertEqual(first["id"], again["id"])

    def test_a_newer_database_is_refused_not_rewritten(self):
        self.store._set_meta("schema", store_mod.SCHEMA_VERSION + 1)
        with self.assertRaises(RuntimeError):
            store_mod.Store(self.path)


class TestVoiceNeverDeletesABox(unittest.TestCase):
    def setUp(self):
        self.calls = []
        for name, value in (("EXPOSED_ONLY", True),
                            ("_addon_call", lambda *a, **k: self.calls.append(a) or {"ok": True})):
            self.addCleanup(setattr, ha_mcp_server, name, getattr(ha_mcp_server, name))
            setattr(ha_mcp_server, name, value)

    def test_delete_is_refused_in_the_tool_and_at_call_service(self):
        self.assertIn("error", ha_mcp_server.handle_tool_call("boxes_edit", {"action": "delete", "box": "Shed"}))
        self.assertEqual(self.calls, [])
        self.assertIsNotNone(ha_mcp_server._voice_service_refusal("boxes", "delete_box", {"box": "Shed"}, []))

    def test_the_to_do_list_is_no_way_round_it(self):
        registry = ha_mcp_server._PROTECTED_SCOPES
        self.addCleanup(registry.update, dict(registry))
        registry.update(at=time.time(), entities={"todo.house_jobs": {"platform": "boxes"},
                                                  "todo.shopping": {"platform": "local_todo"}})
        for service in ("remove_item", "remove_completed_items"):
            for data in ({"entity_id": "todo.boxes"}, {"entity_id": ["todo.shopping", "todo.Boxes_2"]},
                         {"target": {"entity_id": "todo.house_jobs"}}, {"area_id": "study"},
                         {"entity_id": "all"}, {"entity_id": "todo.shopping", "device_id": "abc"}):
                self.assertIsNotNone(ha_mcp_server._voice_service_refusal(
                    "todo", service, {"item": "Shed", **data}, []), data)
            self.assertIsNone(ha_mcp_server._voice_service_refusal(
                "todo", service, {"item": "Milk", "entity_id": "todo.shopping"}, []))
        self.assertIsNone(ha_mcp_server._voice_service_refusal(
            "todo", "update_item", {"item": "Shed", "entity_id": "todo.boxes"}, []))

    def test_adding_and_finishing_reach_the_app(self):
        ha_mcp_server.handle_tool_call("boxes_edit", {"action": "add", "text": "Shed", "cost": 5})
        ha_mcp_server.handle_tool_call("boxes_edit", {"action": "finish", "box": "Shed"})
        self.assertEqual(self.calls, [("boxes", "add_box", {"text": "Shed", "cost": 5, "by": "brAIn"}),
                                      ("boxes", "complete_box", {"by": "brAIn", "box": "Shed"})])
        self.assertIsNone(ha_mcp_server._voice_service_refusal("boxes", "add_box", {"text": "Shed"}, []))


if __name__ == "__main__":
    unittest.main()
