#!/usr/bin/env python3
"""What brAIn holds on disk about the house is never lost without a word: the
findings, the answers given to them and the To Do list, when a file cannot be
read and when a store is full.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path
from unittest import mock

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "brain" / "panel"))
sys.path.insert(0, str(BASE_DIR / "tests"))

import findings_store  # noqa: E402
import todo_store  # noqa: E402

from panel_case import PanelCase  # noqa: E402

ROW = {"severity": "critical", "detail": "It was seen.", "fix": "Look at it.",
       "source": "check:test.rule"}


class TestAFileThatCannotBeRead(PanelCase):
    def kept(self, path):
        return [p.read_text() for p in path.parent.iterdir()
                if p.name.startswith(f"{path.name}.unreadable-")]

    def test_a_damaged_file_is_kept_beside_the_new_one(self):
        todo_store.add("Mow the lawn")
        damaged = '{"findings": [{"text": "The boiler'
        for path, change in (
                (findings_store.FINDINGS_FILE,
                 lambda: findings_store.add("Something new", **ROW)),
                (findings_store.SETTLED_FILE,
                 lambda: findings_store.remember_answer(
                     "a report", "A report", "ignored")),
                (todo_store.TODO_FILE, lambda: todo_store.add("Water it"))):
            path.write_text(damaged)
            self.assertTrue(change())
            self.assertEqual(self.kept(path), [damaged], path.name)
        self.assertEqual(len(findings_store.list_all()), 1)

    def test_a_file_that_would_not_open_is_not_written_over(self):
        findings_store.add("The boiler has stopped", **ROW)
        before = findings_store.FINDINGS_FILE.read_bytes()
        with mock.patch.object(Path, "read_text",
                               side_effect=OSError(24, "Too many open files")):
            self.assertEqual(findings_store.list_all(), [])
            self.assertFalse(findings_store.readable())
            with self.assertRaises(OSError):
                findings_store.add("Something new", **ROW)
        self.assertEqual(findings_store.FINDINGS_FILE.read_bytes(), before)


class TestAFullStore(PanelCase):
    def test_what_waits_on_a_person_outlives_what_brain_set_aside(self):
        old = int(time.time()) - 10_000_000
        findings_store._write(
            [dict(ROW, ts=old, text="The boiler has stopped", status="open")]
            + [dict(ROW, ts=old + i, text=f"Set aside {i}", status="held")
               for i in range(1, findings_store.MAX_FINDINGS)])
        findings_store.add("Something new", **ROW)
        self.assertEqual(
            {f["text"] for f in findings_store.list_all("open")},
            {"The boiler has stopped", "Something new"})

    def test_an_ignore_outlives_a_thousand_done(self):
        old = int(time.time()) - 10_000_000
        findings_store.remember_answer("the camera", "The camera", "ignored")
        [ignored] = findings_store._load_settled()
        findings_store._write_settled(
            [dict(ignored, ts=old)]
            + [{"key": f"k {i}", "text": f"K {i}", "kind": "fixed",
                "ts": old + i, "source": "check:test.rule"}
               for i in range(1, findings_store.MAX_SETTLED)])
        findings_store.remember_answer("another", "Another", "fixed")
        self.assertTrue(findings_store.is_known("The camera"))
        self.assertTrue(findings_store.is_known("Another"))


if __name__ == "__main__":
    import unittest
    unittest.main()
