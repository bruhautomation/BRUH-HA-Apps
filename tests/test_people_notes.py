"""A line about somebody is kept whatever alphabet it is written in, and a
notes file is never deleted with a line brAIn did not take."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "brain" / "panel"))

import people  # noqa: E402

LINES = ("Работает по ночам", "Любит орхидеи", "喜欢安静的早晨")


class TestNotesInAnyAlphabet(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = os.path.join(tmp.name, "notes")
        os.mkdir(self.folder)
        Path(self.folder, "anna.md").write_text(
            "# Anna\n\n" + "".join(f"- {text}\n" for text in LINES), encoding="utf-8")
        self.data = {"people": {"person.anna": {"name": "Anna", "lines": []}}}

    def texts(self):
        return {ln["text"] for ln in self.data["people"]["person.anna"]["lines"]}

    def test_every_line_is_kept_before_the_file_goes(self):
        people.import_folder(self.data, self.folder)
        self.assertEqual(self.texts(), set(LINES))
        self.assertEqual(people.delete_folder(self.data, self.folder),
                         {"deleted": 1, "kept": 0})

    def test_a_file_an_earlier_version_called_taken_stays(self):
        # It keyed every such line as "", so one line stood for all three.
        self.data["folder"] = {"anna.md": {"person": "person.anna", "keys": [""]}}
        self.assertEqual(people.delete_folder(self.data, self.folder),
                         {"deleted": 0, "kept": 1})
        people.import_folder(self.data, self.folder)
        self.assertEqual(self.texts(), set(LINES))


if __name__ == "__main__":
    unittest.main()
