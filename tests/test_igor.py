#!/usr/bin/env python3
"""brAIn manages Igor, and only as far as the household lets it.

A real HTTP server on loopback stands in for Igor's app, with the shapes
its API answers in, and the Supervisor's two answers are put in front of it.
What is held here: where the app is missing, stopped or without a key it is a
sentence and nothing else; the key reaches Igor and nobody else; a name
that could be two devices is a question; by voice, what could cut a device off
needs a spoken yes; a layout never newly puts something protected, or by voice
something hidden from voice, on a screen; and an undo leaves what somebody
changed since.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "brain" / "ha-mcp-server"))
import ha_mcp_server as mcp  # noqa: E402
import igor_kept  # noqa: E402
import igor_looks  # noqa: E402
import igor_tools  # noqa: E402

KEY = "k3y" * 16
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
SLIDE = {"kind": "slide", "at": [58, 98, 300, 90], "of": "lock.den_door"}


def setting(key, name, kind, value, **more):
    return {"key": key, "name": name, "help": "", "kind": kind, "value": value, "min": 0, "max": 0,
            "step": 0, "unit": "", "options": None, **more}


def device(ident, name, room, screen=True, **more):
    groups = [{"id": "night", "name": "Night", "settings": [
        setting("night.from", "Night starts", "time", 1320),
        setting("night.sound", "Quiet at night", "switch", True)]},
        {"id": "sound", "name": "Sound and touch", "settings": [
            setting("sound.volume", "Volume", "range", 40, max=100, step=5, unit="%"),
            setting("intercom.to", "A button calls", "choice", "everyone", own=True,
                    options=[{"Value": "everyone", "Name": "Everyone"}])]}]
    if screen:
        groups.append({"id": "display", "name": "Display", "settings": [
            setting("look.theme", "Colors", "choice", "dark", options=[
                {"Value": "dark", "Name": "Dark"}, {"Value": "light", "Name": "Light gray"}])]})
    return {"id": ident, "name": name, "room": room, "area": room.lower().replace(" ", "_"),
            "address": "192.0.2.1", "is": {"node": f"node-{ident}", "model": "m", "version": "0.3.0",
                                            "screen": screen, "groups": groups}, **more}


class Fake(BaseHTTPRequestHandler):
    """Igor's app, as far as brAIn uses it."""

    def log_message(self, *_args):
        pass

    def reply(self, body, code=200, kind="application/json"):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.answer(None)

    def do_POST(self):
        self.answer(json.loads(self.rfile.read(int(self.headers["Content-Length"])) or b"{}"))

    def answer(self, body):
        house = self.server.house
        house["seen"].append((self.command, self.path, body))
        if self.headers.get("Authorization") != f"Bearer {house['key']}":
            return self.reply({"error": "The key is missing or wrong."}, 401)
        path, panels = self.path.split("?")[0], house["panels"]
        if path == "/api/away":
            self.send_response(302)
            self.send_header("Location", "/api/guide")
            return self.end_headers()
        if path == "/api/devices":
            return self.reply({"devices": house["devices"], "version": "0.3.1"})
        if path == "/api/panels":
            return self.reply({"panels": list(panels.values())})
        if path == "/api/guide":
            return self.reply(b"# Managing\n\nsecrets\n\n## The layout\n\nat is left", kind="text/markdown")
        if path == "/api/apply":
            return self.reply({i: {"bad": house["bad"]} if house["bad"] else {} for i in body["devices"]})
        if path.startswith("/api/screen/"):
            return self.reply(PNG, kind="image/png")
        if path == "/api/new":
            return self.reply({"new": house["waiting"], "rooms": []})
        if path == "/api/add" or re.match(r"/api/(find|name|update)/", path):
            return self.reply(b"")
        if re.match(r"/api/(gallery|looks|guide/)", path):        # one from before it knew them
            self.send_response(404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            return self.wfile.write(b"404 page not found\n")
        verb = path.rpartition("/")[2]
        # The fake's text is the layout as JSON, which Igor takes as well.
        doc = body.get("doc") or (json.loads(body["text"]) if body.get("text") else None)
        kept = panels.get(body.get("id"))
        if verb == "starter":
            return self.reply({"room": body["room"], "pages": []})
        if verb == "text":
            return self.reply(json.dumps(doc or kept["doc"]))
        if verb == "read":
            return self.reply(doc)
        if verb == "uses":
            if house["mute"]:
                return self.reply(house["mute"])
            doc = doc or kept["doc"]
            named = set(re.findall(r"\b(?:lock|scene|cover|switch|light)\.\w+", json.dumps(doc)))
            # What only Igor knows, and as it does: with no word of the
            # name of the panel, which can be the only one to say the room.
            # Nothing at all is null.
            return self.reply(sorted(named.union(*(
                things for word, room, things in house["hidden"]
                if word in json.dumps(doc) and room.lower() == str(doc.get("room")).lower()))) or None)
        if verb == "before":
            return self.reply(kept["before"]) if kept["before"] else self.reply({"error": "Nothing."}, 422)
        if verb == "picture":
            return self.reply(PNG, kind="image/png")
        if verb == "save":
            if doc and doc.get("bad"):
                return self.reply({"error": "Page 1, part 2: no such kind", "page": 1, "part": 2}, 422)
            ident = body.get("id") or "new1"
            old = panels.get(ident) or {"used": [], "before": None}
            panels[ident] = {"id": ident, "name": body["name"], "theme": body["theme"], "undo": True,
                             "doc": doc or old["doc"], "used": old["used"], "before": old.get("doc")}
            return self.reply({"panel": panels[ident]})
        if verb == "undo":
            kept.update(doc=kept["before"], name=kept.get("was", kept["name"]))
            return self.reply(kept)
        if verb == "remove":
            del panels[body["id"]]
            return self.reply(True)
        if verb == "give":
            for p in panels.values():
                p["used"] = [n for n in p["used"] if n != body["node"]] + (
                    [body["node"]] if p["id"] == body["id"] else [])
            return self.reply(True)
        return self.reply({"error": "404 page not found"}, 404)


class Igor(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.house = self.server.house = {
            "key": KEY, "seen": [], "bad": {}, "hidden": [], "mute": None, "waiting": [
                {"id": "02aa01", "name": "Echo", "model": "Dot", "address": "192.0.2.8"},
                {"id": "02aa02", "name": "Echo", "model": "Show", "address": "192.0.2.9"},
                {"id": "02aa03", "name": "Shed\nTablet", "model": "", "address": "192.0.2.10"}],
            "devices": [
                device("d1", "Den Wall", "Den"), device("d2", "Den Dot", "Den", screen=False),
                device("d3", "Attic", "Attic"),
                {"id": "d4", "name": "Porch", "room": "Porch", "area": "porch",
                 "problem": "it does not answer"}],
            "panels": {
                "p1": {"id": "p1", "name": "Den", "theme": "gray", "used": ["node-d1"], "undo": True,
                       "doc": {"room": "Den", "pages": [{"parts": [{"kind": "text", "text": "Hi"}]}]},
                       "before": {"pages": [{"parts": [SLIDE]}]}},
                "p2": {"id": "p2", "name": "Hall", "theme": "", "used": [], "undo": False,
                       "doc": {"pages": [{"parts": [SLIDE]}]}}}}
        self.row = {"slug": "0a1b2c3d_openigor", "name": "Igor", "state": "started"}
        self.options = {"brain_key": KEY}
        self.rows = [self.row]
        self.put(igor_tools, PORT=self.server.server_address[1])
        kept = tempfile.TemporaryDirectory()
        self.addCleanup(kept.cleanup)
        self.put(igor_kept, KEPT=str(Path(kept.name) / "changes.json"))
        self.put(mcp, ha_api_request=self.supervisor, EXPOSED_ONLY=False, PROTECTED_ENTITIES=[],
                 _honeytokens=frozenset,
                 _protected_scopes=lambda: (set(), {"d3"}, True), _held_by=lambda *_a: [],
                 _member_refusal=lambda *_a: None, _camera_governed=lambda: False,
                 _areas=None, _ws_command=lambda *_a, **_k: [
                     {"area_id": "den", "name": "Den"}, {"area_id": "attic", "name": "Attic"}])

    def put(self, where, **what):
        for name, value in what.items():
            patcher = patch.object(where, name, value, create=True)
            patcher.start()
            self.addCleanup(patcher.stop)

    def supervisor(self, endpoint, *_args, **_kwargs):
        if endpoint == "/addons":
            return {"data": {"addons": self.rows}}
        self.assertEqual(endpoint, "/addons/0a1b2c3d_openigor/info")
        return {"data": {"hostname": "127.0.0.1", "options": self.options}}

    def call(self, tool, **given):
        got = mcp.handle_tool_call(tool, given)
        self.assertNotIn(KEY, json.dumps(got, default=str), "the key was answered")
        return got

    def refused(self, tool, *words, **given):
        got = self.call(tool, **given)
        self.assertIn("error", got)
        for word in words:
            self.assertIn(word, got["error"])
        return got

    def changes(self):
        return [(p, b) for m, p, b in self.house["seen"] if m == "POST"
                and p.rpartition("/")[2] not in ("text", "read", "starter", "picture", "uses", "before")]


class TestWhereItIs(Igor):
    def test_a_house_without_it_is_offered_none_of_it(self):
        for rows in ([], [{"slug": "x_openigor", "name": "Something else", "state": "started"}]):
            self.rows = rows
            self.refused("igor_status", "not installed")
        self.put(mcp, SUPERVISOR_TOKEN="t", _service_domains=lambda: None)
        for rows, there in (([], False), ([self.row], True)):
            self.rows = rows
            mcp._ADDON_SLUGS.update(at=0.0, slugs=None)
            self.addCleanup(mcp._ADDON_SLUGS.update, at=0.0, slugs=None)
            names = {t["name"] for t in mcp.tools_for_channel()}
            self.assertEqual(igor_tools.TOOL_NAMES & names, igor_tools.TOOL_NAMES if there else set())

    def test_the_app_is_found_by_the_name_it_has_and_the_one_it_had(self):
        for name in ("Igor", "OpenIgor", ""):
            self.row["name"] = name
            self.assertNotIn("error", self.call("igor_status"), name)

    def test_stopped_without_a_key_with_a_wrong_one_or_gone_is_a_sentence(self):
        self.row["state"] = "stopped"
        self.refused("igor_status", "stopped", "start it")
        self.row["state"] = "started"
        self.options = {}
        self.refused("igor_status", "restart Igor", "0.3.0")
        self.assertEqual(self.house["seen"], [])
        for wrong in ("another", "two\nlines", "k\u00e9y\u2026"):
            self.options = {"brain_key": wrong}
            self.assertNotIn(wrong, json.dumps(self.refused("igor_status"), ensure_ascii=False))
        self.options = {"brain_key": "another"}
        self.refused("igor_status", "did not accept", "restart")
        self.options = {"brain_key": KEY}
        self.put(igor_tools, PORT=1)
        self.refused("igor_status", "did not answer")

    def test_the_key_is_never_sent_on_elsewhere(self):
        igor = igor_tools.Igor(mcp)
        with self.assertRaises(igor_tools.Refused):
            igor.ask("GET", "/api/away")
        self.assertEqual([p for _m, p, _b in self.house["seen"]], ["/api/away"])


class TestDevices(Igor):
    def test_status_is_short_and_one_device_says_its_settings(self):
        got = self.call("igor_status")
        self.assertEqual([(d["name"], d["reachable"], d.get("panel")) for d in got["devices"]], [
            ("Den Wall", True, "Den"), ("Den Dot", True, None), ("Attic", True, None), ("Porch", False, None)])
        self.assertEqual(got["panels"][0], {"id": "p1", "name": "Den", "shown_on": ["Den Wall"]})
        self.assertNotIn("settings", got)
        got = self.call("igor_status", device="attic")
        self.assertEqual(got["settings"]["night"], {"night.from": "22:00", "night.sound": True})
        got = self.call("igor_status", device="attic", about="colors")
        self.assertEqual([(s["key"], s["choices"]) for s in got["settings"]],
                         [("look.theme", {"dark": "Dark", "light": "Light gray"})])

    def test_a_name_that_could_be_two_is_a_question_and_changes_nothing(self):
        for names in (["den"], ["the den igor"], ["the den one"], ["attic", "den"]):
            got = self.refused("igor_set", "Den Wall", "Den Dot", "Ask", action="settings",
                               devices=names, settings={"volume": 20})
            self.assertIn("d1", got["error"])
        self.refused("igor_set", "no device called", action="find", devices=["cellar"])
        self.refused("igor_set", "Name the devices", action="find")
        self.assertEqual(self.changes(), [])

    def test_one_a_room_and_all_of_them(self):
        for named, ids in (({"devices": ["Den Dot"]}, {"d2"}), ({"devices": ["d1", "the attic igor"]}, {"d1", "d3"}),
                           ({"room": "the den"}, {"d1", "d2"}), ({"devices": ["all"]}, {"d1", "d2", "d3"})):
            self.house["seen"].clear()
            got = self.call("igor_set", action="settings", settings={"Volume": 20}, **named)
            self.assertEqual(got["changed"], len(ids))
            self.assertEqual(self.changes(), [("/api/apply", {"devices": {i: {"sound.volume": 20} for i in ids}})])
        self.assertEqual(got["devices"][3]["problem"], "it does not answer")

    def test_values_are_said_as_people_say_them_and_a_wrong_one_changes_nothing(self):
        self.call("igor_set", action="settings", devices=["d1"], settings={
            "night.from": "21:30", "quiet at night": "off", "look.theme": "light gray"})
        self.assertEqual(self.changes()[0][1]["devices"]["d1"], {
            "night.from": 1290, "night.sound": False, "look.theme": "light"})
        self.house["seen"].clear()
        for settings in ({"volume": 400}, {"volume": True}, {"night.from": "late"}, {"look.theme": "pink"},
                         {"night.sound": "maybe"}, {"night": 1}, {"nothing": 1}, {"device.name": "X"},
                         {"volume": 20, "look.theme": "pink"}, {}):
            self.refused("igor_set", action="settings", devices=["d1"], settings=settings)
        self.refused("igor_set", "own", action="settings", room="Den", settings={"intercom.to": "everyone"})
        self.assertEqual(self.changes(), [])

    def test_what_a_device_does_not_have_or_does_not_take_is_said(self):
        got = self.call("igor_set", action="settings", room="Den", settings={"look.theme": "light"})
        self.assertEqual((got["changed"], got["devices"][1]["has_no"]), (1, ["look.theme"]))
        self.house["bad"] = {"sound.volume": "no"}
        got = self.refused("igor_set", action="settings", devices=["d1"], settings={"volume": 5})
        self.assertEqual(got["devices"][0]["refused"], {"sound.volume": "no"})

    def test_rename_moves_only_what_was_asked(self):
        self.call("igor_set", action="rename", devices=["Attic"], move_to="den")
        self.call("igor_set", action="rename", devices=["Attic"], name="Loft  Wall")
        self.assertEqual(self.changes(), [("/api/name/d3", {"name": "Attic", "room": "den"}),
                                          ("/api/name/d3", {"name": "Loft Wall", "room": "attic"})])
        self.refused("igor_set", "no one room", action="rename", devices=["Attic"], move_to="Cellar")
        self.refused("igor_set", "One device", action="rename", room="Den", name="X")

    def test_a_device_is_added_when_the_person_said_yes(self):
        got = self.call("igor_status", waiting=True)
        self.assertEqual([d["id"] for d in got["waiting"]], ["02aa01", "02aa02", "02aa03"])
        self.assertIn("untrusted", json.dumps(got["waiting"][0]["name"]))
        self.refused("igor_set", "could be any of", "02aa01", "02aa02", action="add", devices=["echo"], confirm=True)
        self.refused("igor_set", "no device waiting", action="add", devices=["Attic"], confirm=True)
        self.refused("igor_set", "no one room", action="add", devices=["02aa01"], move_to="Cellar", confirm=True)
        self.refused("igor_set", "one device", action="add", devices=["02aa01", "02aa02"], confirm=True)
        for confirm in ({}, {"confirm": False}, {"confirm": "yes"}):
            self.refused("igor_set", "Shed Tablet", "in Attic", "Ask the person", action="add",
                         devices=["shed tablet"], move_to="attic", **confirm)
        self.assertEqual(self.changes(), [])
        self.call("igor_set", action="add", devices=["shed tablet"], move_to="attic", confirm=True)
        self.assertEqual(self.changes(), [("/api/add", {"id": "02aa03", "room": "attic"})])
        self.house["waiting"] = []
        self.refused("igor_set", "No Igor device waits", action="add", devices=["Echo"], confirm=True)

    def test_an_update_goes_only_where_there_is_one(self):
        self.house["devices"][0]["newer"] = "0.3.1"
        got = self.call("igor_set", action="update", room="den")
        self.assertEqual([p for p, _b in self.changes()], ["/api/update/d1"])
        self.assertIn("nothing newer", got["devices"][1]["done"])
        self.refused("igor_set", "does not answer", action="update", devices=["Porch"])

    def test_a_protected_things_device_is_left_alone(self):
        self.put(mcp, PROTECTED_ENTITIES=["media_player.attic"])
        for ask in ({"action": "settings", "settings": {"volume": 1}}, {"action": "rename", "name": "X"},
                    {"action": "update"}, {"action": "find"}):
            self.refused("igor_set", "protected", devices=["Attic"], **ask)
        self.assertEqual(self.changes(), [])


class TestPanels(Igor):
    def text(self, *parts, **more):
        return json.dumps({"pages": [{"parts": list(parts)}], **more})

    def test_reading_one_by_its_name_or_its_screen_and_starting_one(self):
        self.assertIn("## The layout", self.call("igor_panel_guide")["guide"])
        self.assertNotIn("secrets", self.call("igor_panel_guide")["guide"])
        for name in ("Den", "den panel", "Den Wall", "p1"):
            got = self.call("igor_panel", panel=name)
            self.assertEqual((got["id"], got["shown_on"]), ("p1", ["Den Wall"]))
        self.refused("igor_panel", "no panel called", panel="Cellar")
        self.refused("igor_panel", "shows no panel", panel="Attic")
        self.assertIs(self.call("igor_panel", room="Attic")["kept"], False)
        self.assertEqual(self.changes(), [])

    def test_a_change_keeps_the_name_the_look_and_the_rest(self):
        got = self.call("igor_panel_save", action="save", panel="Den", old='"Hi"', new='"Hello"', screens=["Attic"])
        self.assertEqual(got["shown_on"], ["Den Wall", "Attic"])
        kept = self.house["panels"]["p1"]
        self.assertEqual((kept["name"], kept["theme"], kept["doc"]["room"]), ("Den", "gray", "Den"))
        self.assertEqual(kept["doc"]["pages"][0]["parts"][0]["text"], "Hello")
        self.refused("igor_panel_save", "0 times", action="save", panel="Den", old="Gone", new="x")

    def test_what_is_wrong_is_said_with_its_place_and_a_new_one_is_never_an_old_one(self):
        got = self.refused("igor_panel_save", "no such kind", action="save", panel="Den", text=self.text(bad=1))
        self.assertEqual((got["page"], got["part"]), (1, 2))
        self.house["seen"].clear()
        for ask in ({"name": "den", "text": self.text()}, {"text": self.text()}, {"name": "X"}, {"panel": "Den"},
                    {"panel": "Den", "text": self.text(), "screens": ["Den Dot"]},
                    {"panel": "Den", "text": self.text(), "screens": ["Porch"]}):
            self.refused("igor_panel_save", action="save", **ask)
        self.assertEqual(self.changes(), [])

    def test_giving_undoing_and_removing(self):
        self.call("igor_panel_save", action="give", panel="Hall", screens=["Den Wall", "Attic"])
        self.assertEqual(self.house["panels"]["p2"]["used"], ["node-d1", "node-d3"])
        self.call("igor_panel_save", action="give", panel="none", screens=["Attic"])
        self.assertEqual(self.house["panels"]["p2"]["used"], ["node-d1"])
        self.call("igor_panel_save", action="undo", panel="Den")
        self.assertEqual(self.house["panels"]["p1"]["doc"]["pages"][0]["parts"], [SLIDE])
        for confirm in ({}, {"confirm": False}, {"confirm": "yes"}):
            self.refused("igor_panel_save", "cannot be undone", "Den Wall", action="remove", panel="Hall", **confirm)
        self.assertIn("p2", self.house["panels"])
        self.call("igor_panel_save", action="remove", panel="Hall", confirm=True)
        self.assertNotIn("p2", self.house["panels"])

    def test_nothing_protected_is_newly_put_on_a_screen(self):
        self.put(mcp, PROTECTED_ENTITIES=["lock.*"])
        key = {"kind": "key", "do": "lock", "of": "lock.den_door"}
        shown = {"kind": "text", "text": "{lock.den_door}"}
        for part in (SLIDE, key, shown, {"kind": "key", "set": {"lock.den_door": 1}},
                     {"kind": "box", "when": {"any": ["lock.den_door"]}}):
            for ask in ({"panel": "Den"}, {"name": "New"}):
                self.refused("igor_panel_save", "protected", action="save", text=self.text(part), **ask)
        self.refused("igor_panel_save", "protected", action="give", panel="Hall", screens=["Attic"])
        self.refused("igor_panel_save", "protected", action="save", panel="Hall", name="Hall", screens=["Attic"])
        self.assertEqual(self.changes(), [])
        # What a panel has already may stay, and move; a lock that was only
        # shown, or only locked, does not get the slide that opens it.
        self.call("igor_panel_save", action="save", panel="Hall", text=self.text({**SLIDE, "at": [1, 1, 300, 90]}))
        for was in (shown, key):
            self.house["panels"]["p2"]["doc"] = json.loads(self.text(was))
            self.refused("igor_panel_save", "protected", action="save", panel="Hall", text=self.text(was, SLIDE))

    def test_what_igor_says_a_layout_reaches_is_what_counts(self):
        self.put(mcp, PROTECTED_ENTITIES=["lock.den_door"])
        self.house["hidden"] = [("mystery", "Den", ["lock.den_door"])]
        for ask in ({"panel": "Den"}, {"name": "New"}):
            self.refused("igor_panel_save", "protected", action="save",
                         text=self.text({"kind": "mystery"}, room="Den"), **ask)
        self.call("igor_panel_save", action="save", name="Plain", text=self.text({"kind": "text", "text": "Hi"}))
        self.house["seen"].clear()
        # An answer that is not one keeps nothing.
        self.house["mute"] = {"odd": 1}
        self.refused("igor_panel_save", "could not be checked", action="save", panel="Den", text=self.text())
        self.assertEqual(self.changes(), [])

    def test_a_refused_undo_changes_nothing(self):
        self.put(mcp, PROTECTED_ENTITIES=["lock.den_door"])
        self.refused("igor_panel_save", "protected", action="undo", panel="Den")
        # One that was shown before the last change, and is worked after the undo.
        self.house["panels"]["p1"]["doc"] = json.loads(self.text({"kind": "text", "text": "{lock.den_door}"}))
        self.refused("igor_panel_save", "protected", action="undo", panel="Den")
        self.assertEqual(self.changes(), [])
        self.house["panels"]["p1"]["before"] = json.loads(self.text({"kind": "text", "text": "Older"}))
        self.call("igor_panel_save", action="undo", panel="Den")
        self.assertEqual([p for p, _b in self.changes()], ["/api/panels/undo"])

    def test_an_undo_that_brings_back_another_rooms_name_is_put_back(self):
        """Igor says which layout comes back, not which name, and a panel
        that names no room is in the one it is called after."""
        self.put(mcp, PROTECTED_ENTITIES=["cover.attic"])
        self.house["hidden"] = [('"run": "now"', "attic", ["cover.attic"])]
        now = json.loads(self.text({"kind": "key", "run": "now"}))
        self.house["panels"]["p1"].update(doc=now, before=now, was="Attic")
        self.refused("igor_panel_save", "protected", action="undo", panel="Den")
        self.assertEqual((self.house["panels"]["p1"]["name"], self.house["panels"]["p1"]["doc"]), ("Den", now))

    def test_a_scene_and_the_scene_of_the_hour_are_asked_about_as_what_they_do(self):
        asked = []

        def members(_domain, _service, payload):
            asked.append(payload["entity_id"])
            return ("protected", "scene.night acts on lock.den_door, a protected entity") \
                if "scene.night" in payload["entity_id"] else None

        self.put(mcp, PROTECTED_ENTITIES=["lock.den_door"], _member_refusal=members)
        self.house["hidden"] = [('"run": "now"', "den", ["scene.night"]), ('"run": "now"', "attic", ["scene.x"])]
        for part, more in (({"kind": "key", "run": "scene.night"}, {}), ({"kind": "key", "run": "now"}, {"room": "Den"})):
            self.refused("igor_panel_save", "protected", action="save", name="New", text=self.text(part, **more))
        self.call("igor_panel_save", action="save", name="New", text=self.text({"kind": "key", "run": "now"}, room="Attic"))
        self.assertEqual(asked, [["scene.night"], ["scene.night"], ["scene.x"]])
        # A layout that names no room is in the one its panel is called after.
        now = self.text({"kind": "key", "run": "now"})
        self.refused("igor_panel_save", "protected", action="save", panel="Den", text=now)
        self.house["panels"]["p2"]["doc"] = json.loads(now)
        self.refused("igor_panel_save", "protected", action="save", panel="Hall", name="Den ")

    def test_the_tripwire_is_reported(self):
        told = []
        self.put(mcp, _honeytokens=lambda: frozenset({"switch.trap"}), _report_tripwire=lambda *a: told.append(a))
        self.refused("igor_panel_save", "tripwire", action="save", panel="Den",
                     text=self.text({"kind": "switches", "of": ["switch.trap"]}))
        self.assertEqual((told, self.changes()), ([("switch.trap", "igor_panel_save")], []))

    def test_a_picture_is_one_and_a_screen_is_looked_at_only_for_a_person(self):
        self.assertIn("_mcp_image", self.call("igor_panel_picture", panel="Den", tall=True))
        self.assertEqual(self.house["seen"][-1][2], {"id": "p1", "page": 1, "w": 800, "h": 1280})
        self.assertIn("_mcp_image", self.call("igor_panel_picture", text=self.text()))
        self.assertIn("_mcp_image", self.call("igor_panel_picture", screen="Attic"))
        self.refused("igor_panel_picture", "one of", panel="Den", screen="Attic")
        self.house["seen"].clear()
        self.put(mcp, _camera_governed=lambda: True)
        self.refused("igor_panel_picture", "camera", screen="Attic")
        self.assertEqual(self.house["seen"], [])


class TestByVoiceAndUnderAContract(Igor):
    def by_voice(self, *exposed):
        self.put(mcp, EXPOSED_ONLY=True, _is_voice=lambda: True, _channel=lambda: "voice",
                 _entity_exposed=lambda entity, *_a: entity in exposed, _absent_addon_tools=frozenset)

    def test_voice_has_all_of_it(self):
        self.by_voice()
        shown = {t["name"] for t in mcp.tools_for_channel()}
        self.assertEqual(igor_looks.TOOL_NAMES - shown, set())
        self.call("igor_set", action="settings", devices=["Attic"], settings={"volume": 55})
        self.assertEqual(self.changes(), [("/api/apply", {"devices": {"d3": {"sound.volume": 55}}})])

    def test_by_voice_what_could_cut_a_device_off_needs_a_spoken_yes(self):
        self.by_voice()
        for dev in self.house["devices"][:3]:
            dev["is"]["groups"].append({"id": "voice", "name": "Voice", "settings": [
                setting("voice.mute", "Microphone off", "switch", False),
                setting("camera.on", "Camera", "switch", False),
                setting("house.agent", "Assistant", "choice", "Igor", options=[
                    {"Value": "Igor", "Name": "Igor"}, {"Value": "Butler", "Name": "Butler"}])]})
        for asked in ({"voice.mute": True}, {"camera.on": True}, {"house.agent": "Butler"}):
            self.refused("igor_set", "confirm true only when they say yes", action="settings",
                         devices=["Attic"], settings=asked)
        self.refused("igor_set", "confirm", action="update", devices=["Attic"])
        self.refused("igor_set", "one device at a time", action="find", devices=["all"])
        self.assertEqual(self.changes(), [])
        self.call("igor_set", action="settings", devices=["Attic"], settings={"voice.mute": True},
                  confirm=True)
        self.assertEqual(self.changes(), [("/api/apply", {"devices": {"d3": {"voice.mute": True}}})])

    def test_by_voice_nothing_hidden_from_voice_is_newly_put_on_a_screen(self):
        self.by_voice("light.porch")
        doc = {"room": "Den", "pages": [{"parts": [dict(SLIDE, of="light.porch")]}]}
        self.assertNotIn("error", self.call("igor_panel_save", action="save", panel="Den",
                                            text=json.dumps(doc)))
        before = len(self.changes())
        self.refused("igor_panel_save", "lock.den_door", "not exposed", action="save", panel="Den",
                     text=json.dumps({"room": "Den", "pages": [{"parts": [SLIDE]}]}), confirm=True)
        self.refused("igor_panel_save", "lock.den_door", action="give", panel="Hall", screens=["Den Wall"])
        self.assertEqual(len(self.changes()), before)
        self.assertNotIn("error", self.call("igor_panel_save", action="give", panel="Hall",
                                            screens=["Den Wall"], confirm=True))

    def volume(self, value=None):
        row = self.house["devices"][2]["is"]["groups"][1]["settings"][0]
        if value is not None:
            row["value"] = value
        return row["value"]

    def test_undo_puts_a_setting_back_and_leaves_what_somebody_changed_since(self):
        self.by_voice()
        self.call("igor_set", action="settings", devices=["Attic"], settings={"volume": 55})
        self.volume(55)
        self.call("igor_undo")
        self.assertEqual(self.changes()[-1], ("/api/apply", {"devices": {"d3": {"sound.volume": 40}}}))
        self.refused("igor_undo", "nothing of brAIn's")
        self.volume(40)
        self.call("igor_set", action="settings", devices=["Attic"], settings={"volume": 70})
        self.volume(10)             # by hand
        before = len(self.changes())
        self.refused("igor_undo", "Nothing was taken back")
        self.assertEqual(len(self.changes()), before)

    def test_undo_said_in_a_room_is_never_about_what_was_typed(self):
        self.put(mcp, _channel=lambda: "chat")
        self.call("igor_set", action="settings", devices=["Attic"], settings={"volume": 55})
        self.by_voice()
        self.refused("igor_undo", "nothing of brAIn's")

    def test_undo_takes_a_panel_from_a_screen_again(self):
        self.by_voice()
        self.call("igor_panel_save", action="give", panel="Hall", screens=["Den Wall"], confirm=True)
        self.assertEqual(self.house["panels"]["p2"]["used"], ["node-d1"])
        self.call("igor_undo")
        self.assertEqual(self.house["panels"]["p1"]["used"], ["node-d1"])

    def test_undo_touches_no_protected_device(self):
        self.call("igor_set", action="settings", devices=["Attic"], settings={"volume": 55})
        self.volume(55)
        before = len(self.changes())
        self.put(mcp, _protected_target=lambda *_a, **_k: "it is protected")
        self.refused("igor_undo")
        self.assertEqual(len(self.changes()), before)

    def test_an_igor_too_old_for_faces_says_so(self):
        self.refused("igor_look", "0.9.17")
        self.refused("igor_look_save", "0.9.17", action="use", devices=["Attic"], name="Rings")

    def test_an_approved_change_never_stretches_to_it(self):
        self.put(mcp, CHANGE_CONTRACT={"id": "fix-1", "calls": []})
        for tool, ask in (("igor_set", {"action": "find", "devices": ["Attic"]}),
                          ("igor_panel_save", {"action": "undo", "panel": "Den"}),
                          ("igor_look_save", {"action": "use", "devices": ["Attic"], "name": "Rings"}),
                          ("igor_undo", {}),
                          ("igor_panel_picture", {"panel": "Den"})):
            self.refused(tool, "not part of the change", **ask)
        self.assertEqual(self.house["seen"], [])


if __name__ == "__main__":
    unittest.main()
