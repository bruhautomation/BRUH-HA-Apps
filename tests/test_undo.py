#!/usr/bin/env python3
"""An undo puts back what was there, and nothing else.

`brain undo`, Undo on a card and Undo in History all read one journal: the
copy a file was in before an edit. A copy that is thrown away, or that is
not from before the edit, is somebody's file lost behind a button that says
Undo.
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "brain" / "panel"))

import automation_writer  # noqa: E402
import unfix  # noqa: E402

HOOK = BASE_DIR / "brain" / "scripts" / "brain-edit-snapshot.py"


def load_hook():
    spec = importlib.util.spec_from_file_location("edit_snapshot_hook", HOOK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class JournalCase(unittest.TestCase):
    """The hook and the panel's writer over one journal and one /config."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = Path(tmp.name).resolve() / "config"
        self.config.mkdir()
        journal = Path(tmp.name).resolve() / "edits"
        self.hook = load_hook()
        for module in (self.hook, automation_writer):
            for name, value in (("JOURNAL_DIR", journal),
                                ("SNAP_DIR", journal / "snapshots"),
                                ("INDEX", journal / "index.jsonl"),
                                ("MADE", journal / "made.txt")):
                p = patch.object(module, name, value)
                p.start()
                self.addCleanup(p.stop)
        for p in (patch.object(self.hook, "WATCH_ROOTS", (str(self.config),)),
                  patch.object(self.hook, "make_writable", lambda path: None),
                  patch.object(automation_writer, "CONFIG_DIR",
                               str(self.config))):
            p.start()
            self.addCleanup(p.stop)

    # Off: an edit from before the hook ran again once the edit was made.
    copies_after = True

    def edit(self, path: Path, text: str | None) -> None:
        """One Claude edit: the hook, the change, the hook again. None is one
        a person refused."""
        self.calls = getattr(self, "calls", 0) + 1
        call = {"tool_name": "Edit", "tool_input": {"file_path": str(path)}}
        if self.copies_after:
            call["tool_use_id"] = f"toolu_{self.calls}"
        for event in ("PreToolUse", "PostToolUse"):
            if event == "PostToolUse":
                if text is None:
                    return
                path.write_text(text)
                if not self.copies_after:
                    return
            with patch.object(sys, "stdin", io.StringIO(
                    json.dumps({**call, "hook_event_name": event}))):
                self.assertEqual(self.hook.main(), 0)

    def undo_all(self) -> dict:
        return unfix.revert_edits(unfix.journal_entries(1, time.time() + 1))


class TestTheCopyIsThere(JournalCase):
    def test_a_file_nobody_touched_for_a_month_can_be_undone(self):
        path = self.config / "scripts.yaml"
        path.write_text("original\n")
        old = time.time() - 30 * 86400
        os.utime(path, (old, old))
        self.edit(path, "edited\n")
        self.undo_all()
        self.assertEqual(path.read_text(), "original\n")

    def test_two_edits_in_one_second_undo_to_the_first_original(self):
        path = self.config / "scripts.yaml"
        path.write_text("original\n")
        self.edit(path, "after one\n")
        self.edit(path, "after two\n")
        self.undo_all()
        self.assertEqual(path.read_text(), "original\n")


SECRET = ('- id: "1"\n  alias: one\n  triggers: []\n  actions:\n'
          '  - action: notify.x\n    data:\n      code: !secret pin\n'
          '- id: "2"\n  alias: two\n  triggers: []\n  actions: []\n')
RULE = {"alias": "new", "triggers": [{"trigger": "time", "at": "20:00:00"}],
        "actions": [{"action": "light.turn_on",
                     "target": {"entity_id": "light.porch"}}]}


class TestTodayIsToday(unittest.TestCase):
    """`brain undo --all-today` on the image, whose `date` is BusyBox and reads
    few of the dates GNU's does. A midnight it could not work out was 0, and
    today was then every edit on record."""

    BUSYBOX = r"@[0-9]+|[0-9-]{10}( [0-9:]{5,8})?"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "snapshots").mkdir()
        (self.root / "bin").mkdir()
        lines = []
        for name, age in (("old", 5 * 86400), ("new", 0)):
            (self.root / f"{name}.yaml").write_text("brain's\n")
            (self.root / "snapshots" / name).write_text("theirs\n")
            lines.append(json.dumps({
                "ts": time.time() - age, "existed": True, "snapshot": name,
                "path": str(self.root / f"{name}.yaml")}))
        # One brAIn made last week: undoing that would delete it.
        (self.root / "made.yaml").write_text("brain's\n")
        lines.insert(0, json.dumps({
            "ts": time.time() - 5 * 86400, "existed": False, "snapshot": "",
            "path": str(self.root / "made.yaml")}))
        # A line the hook was killed in the middle of, before today's.
        lines.insert(2, '{"ts": 17')
        (self.root / "index.jsonl").write_text("\n".join(lines) + "\n")

    def _undo(self, reads: str) -> str:
        shim = self.root / "bin" / "date"
        shim.write_text(f"""#!/bin/bash
for word in "$@"; do
    if [ "$before" = -d ] && ! [[ "$word" =~ ^({reads})$ ]]; then
        echo "date: invalid date '$word'" >&2; exit 1
    fi
    before=$word
done
exec {shutil.which("date")} "$@"
""")
        shim.chmod(0o755)
        done = subprocess.run(
            ["bash", str(HOOK.with_name("brain-undo.sh")), "--all-today"],
            input="yes\n", capture_output=True, text=True, timeout=20,
            env={**os.environ, "BRAIN_EDIT_JOURNAL": str(self.root),
                 "PATH": f"{self.root / 'bin'}:{os.environ['PATH']}"})
        return done.stdout + done.stderr

    def _reads(self, name: str) -> str:
        return (self.root / f"{name}.yaml").read_text()

    def test_an_edit_from_last_week_stays(self):
        self._undo(self.BUSYBOX)
        self.assertEqual([self._reads(n) for n in ("made", "old", "new")],
                         ["brain's\n", "brain's\n", "theirs\n"])

    def test_no_midnight_undoes_nothing(self):
        self.assertIn("nothing was reverted", self._undo("nothing"))
        self.assertEqual({self._reads(n) for n in ("made", "old", "new")},
                         {"brain's\n"})


class TestTheFileStaysReadable(JournalCase):
    """What the writer leaves in automations.yaml is what was there plus
    the one change, and still a file Home Assistant reads."""

    def setUp(self):
        super().setUp()
        (self.config / "configuration.yaml").write_text(
            "automation: !include automations.yaml\n")
        self.path = self.config / "automations.yaml"

    def add(self) -> dict:
        return automation_writer.apply({"ts": 1, "title": "new",
                                        "config": RULE}, protected=[])

    def test_the_first_automation_on_a_new_install(self):
        self.path.write_text("[]")
        out = self.add()
        self.assertTrue(out["ok"], out)
        self.assertEqual(len(automation_writer._loaded(
            self.path.read_text())), 1)
        self.assertTrue(automation_writer.revert(out)["ok"])
        self.assertEqual(self.path.read_text(), "[]")

    def test_a_list_on_one_line_is_left_alone(self):
        self.path.write_text('[{id: "1", alias: a}]\n')
        self.assertFalse(self.add()["ok"])
        self.assertEqual(self.path.read_text(), '[{id: "1", alias: a}]\n')

    def test_a_secret_is_never_written_over_with_nothing(self):
        self.path.write_text(SECRET)
        one = automation_writer._loaded(SECRET)[0]
        self.assertFalse(automation_writer.replace_entry(
            self.path, "1", {**one, "alias": "renamed"}, protected=[])["ok"])
        self.assertEqual(self.path.read_text(), SECRET)
        self.assertTrue(automation_writer.remove_entry(self.path, "2")["ok"])
        self.assertIn("!secret pin", self.path.read_text())


def entry(eid: str, name: str, light: str) -> str:
    return (f"- id: '{eid}'\n  alias: {name}\n  triggers: []\n  actions:\n"
            f"  - action: light.turn_on\n    target:\n"
            f"      entity_id: light.{light}\n")


class TestAnUndoLeavesLaterWorkAlone(JournalCase):
    """Undo on a fixed card stays there for weeks, over a file Home
    Assistant's own editor writes."""

    def setUp(self):
        super().setUp()
        self.path = self.config / "automations.yaml"
        self.path.write_text("# mine\n" + entry("1", "Hall", "hall")
                             + entry("2", "Porch", "porch"))
        self.before = self.path.read_text()
        self.started = time.time()

    def fix(self, *texts: str) -> None:
        for text in texts:
            self.edit(self.path, text)
        self.ended = time.time()
        unfix.note_left(self.started, self.ended)

    def undo(self) -> dict:
        return unfix.revert_edits(
            unfix.journal_entries(self.started, self.ended), self.ended)

    def test_nothing_since_goes_back_byte_for_byte(self):
        self.fix(self.before.replace("light.hall", "light.a"),
                 self.before.replace("light.hall", "light.b"))
        out = self.undo()
        self.assertEqual((out["restored"], out["failed"]),
                         ([str(self.path)], []))
        self.assertEqual(self.path.read_text(), self.before)

    def test_an_automation_added_since_stays(self):
        self.fix(self.before.replace("light.hall", "light.new"))
        # Home Assistant's editor rewrites the whole file, comments gone.
        self.path.write_text(entry("1", "Hall", "new")
                             + entry("2", "'Porch'", "porch")
                             + entry("3", "Mine", "mine"))
        self.assertEqual(self.undo()["failed"], [])
        self.assertEqual(self.path.read_text(),
                         entry("1", "Hall", "hall")
                         + entry("2", "'Porch'", "porch")
                         + entry("3", "Mine", "mine"))

    def test_the_same_automation_changed_since_stays_and_is_named(self):
        self.fix(self.before.replace("light.hall", "light.new"))
        theirs = self.before.replace("light.hall", "light.theirs")
        self.path.write_text(theirs)
        out = self.undo()
        self.assertEqual(out["restored"], [])
        self.assertIn("Hall", out["failed"][0][1])
        self.assertEqual(self.path.read_text(), theirs)

    def test_one_the_fix_removed_comes_back_and_one_it_added_goes(self):
        self.fix("# mine\n" + entry("2", "Porch", "porch")
                 + entry("9", "Fix", "fix"))
        self.path.write_text(self.path.read_text()
                             + entry("3", "Mine", "mine"))
        self.assertEqual(self.undo()["failed"], [])
        ids = automation_writer.entry_ids(self.path.read_text())
        self.assertEqual(sorted(ids), ["1", "2", "3"])

    def test_a_file_that_is_not_a_list_is_left_alone(self):
        script = self.config / "scripts.yaml"
        script.write_text("a: 1\n")
        self.path = script
        self.fix("a: 2\n")
        script.write_text("a: 2\nb: mine\n")
        self.assertTrue(self.undo()["failed"])
        self.assertEqual(script.read_text(), "a: 2\nb: mine\n")

    def test_a_save_while_the_fix_still_ran_stays(self):
        self.edit(self.path, self.before.replace("light.hall", "light.new"))
        self.path.write_text(self.path.read_text() + entry("3", "Mine", "mine"))
        self.fix()
        self.assertEqual(self.undo()["failed"], [])
        self.assertEqual(self.path.read_text(),
                         self.before + entry("3", "Mine", "mine"))

    def test_a_save_a_moment_after_a_chat_edit_stays(self):
        script = self.config / "scripts.yaml"
        script.write_text("a: 1\n")
        self.edit(script, "a: 2\n")
        script.write_text("a: 2\nb: mine\n")
        self.assertTrue(self.undo_all()["failed"])
        self.assertEqual(script.read_text(), "a: 2\nb: mine\n")

    def test_an_edit_somebody_refused_is_not_a_change(self):
        script = self.config / "scripts.yaml"
        script.write_text("a: 1\n")
        self.edit(script, None)
        script.write_text("a: mine\n")
        self.undo_all()
        self.assertEqual(script.read_text(), "a: mine\n")
        [line] = map(json.loads, automation_writer.INDEX.read_text().splitlines())
        self.assertEqual(unfix.nothing_left([line]), {line["ts"]})

    def test_a_chat_beside_the_fix_keeps_its_edit(self):
        self.edit(self.path, self.before.replace("light.hall", "light.new"))
        with patch.dict(os.environ, {"BRAIN_CHANNEL": "chat"}):
            self.edit(self.path, self.path.read_text()
                      + entry("3", "Chat", "chat"))
        self.fix()
        self.assertEqual(self.undo()["failed"], [])
        self.assertEqual(self.path.read_text(),
                         self.before + entry("3", "Chat", "chat"))


class TestTheChangeUnderAnUndoneOne(JournalCase):
    """Once the newest change to a file is undone, the one before it can be,
    and only while nobody else wrote the file between the two."""

    def two_edits(self, between: str) -> tuple[bool, str]:
        now, path = time.time(), self.config / "scripts.yaml"
        path.write_text("a: 1\n")
        for ago, text in ((9000, "a: 2\n"), (3000, f"a: 3\n{between}")):
            with patch.object(self.hook.time, "time", lambda: now - ago):
                self.edit(path, text)
            os.utime(path, (now - ago, now - ago))
            if between and ago == 9000:
                path.write_text(f"a: 2\n{between}")
                os.utime(path, (now - 6000, now - 6000))
        newest, oldest = unfix.journal_entries(1, now)
        self.assertTrue(unfix.put_back(newest)["ok"])
        self.assertEqual(unfix.nothing_left([oldest, newest]), {newest["ts"]})
        self.assertEqual(path.read_text(), f"a: 2\n{between}")
        return unfix.put_back(oldest)["ok"], path.read_text()

    def test_it_goes_back(self):
        self.assertEqual(self.two_edits(""), (True, "a: 1\n"))

    def test_what_a_person_wrote_between_them_stays(self):
        self.assertEqual(self.two_edits("b: mine\n"),
                         (False, "a: 2\nb: mine\n"))


class TestTheSameWithOlderEdits(TestTheChangeUnderAnUndoneOne):
    copies_after = False


class TestUndoneInTheTerminal(JournalCase):
    def test_history_does_not_offer_it_again(self):
        path = self.config / "scripts.yaml"
        path.write_text("a: 1\n")
        for ago, text in ((300, "a: 2\n"), (200, "a: 3\n")):
            self.edit(path, text)
            os.utime(path, (time.time() - ago,) * 2)
        for number in ("1", "2"):
            subprocess.run(["bash", str(HOOK.with_name("brain-undo.sh")), number],
                           check=True, capture_output=True, env={
                               **os.environ,
                               "BRAIN_EDIT_JOURNAL": str(automation_writer.JOURNAL_DIR)})
        self.assertEqual(path.read_text(), "a: 1\n")
        edits = unfix.journal_entries(1, time.time())
        self.assertEqual(unfix.nothing_left(edits), {e["ts"] for e in edits})


class TestAppliedToWhatIsThereNow(JournalCase):
    """A suggestion can wait for weeks. Its yes changes the automation as it
    is that day, not the copy it was offered with."""

    def setUp(self):
        super().setUp()
        import conditions
        import proposals
        import server
        self.server, self.conditions, self.proposals = \
            server, conditions, proposals
        store = self.config.parent / "proposals.json"
        for name, value in (("STORE", store),
                            ("SETTLED_FILE", store.with_name("settled.json")),
                            ("SHARED", self.config / "no" / "no" / "p.json")):
            p = patch.object(proposals, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.path = self.config / "automations.yaml"
        self.path.write_text(entry("1", "Hall", "hall"))
        self.was = server._live_automation("1")

    def offer(self, kind: str, config: dict) -> dict:
        return self.proposals.add({
            "kind": kind, "title": "A change", "config": config, "edits": "1",
            "built_from": self.proposals.config_digest(self.was)})

    def test_a_condition_is_added_to_the_automation_as_it_is(self):
        condition = {"condition": "time", "after": "22:00:00"}
        row = self.offer("condition", self.conditions.with_condition(
            self.was, condition))
        self.path.write_text(entry("1", "Hall", "changed_since"))
        row, why = self.server._press_rebase(row)
        self.assertEqual(why, "")
        self.assertEqual(row["config"], {
            **self.server._live_automation("1"), "conditions": [condition]})

    def test_any_other_edit_is_refused_over_a_changed_automation(self):
        row = self.offer("automation", {**self.was, "mode": "restart"})
        self.assertEqual(self.server._press_rebase(row), (row, ""))
        self.path.write_text(entry("1", "Hall", "changed_since"))
        changed, why = self.server._press_rebase(row)
        self.assertIsNone(changed)
        self.assertIn("changed after", why)


if __name__ == "__main__":
    unittest.main()
