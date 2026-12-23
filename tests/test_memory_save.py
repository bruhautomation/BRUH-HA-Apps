"""An edit of the memory document never drops what was filed meanwhile."""
import asyncio
import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiohttp import web

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain" / "panel"))


class TestMemorySave(unittest.TestCase):
    def setUp(self):
        self.server = importlib.import_module("server")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.doc = Path(tmp.name) / "memory.md"
        for name, value in (("SHARED_MEMORY_FILE", self.doc),
                            ("_reconcile_facts", lambda *a: None)):
            patch = mock.patch.object(self.server, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def save(self, **body):
        request = mock.Mock(json=mock.AsyncMock(return_value=body))
        return asyncio.run(self.server.h_memory_put(request)).status

    def test_a_save_from_an_older_document_is_refused(self):
        self.doc.write_text("- one\n- filed while editing\n")
        with self.assertRaises(web.HTTPConflict):
            self.save(text="- one, edited\n", base="- one\n")
        self.assertEqual(self.doc.read_text(), "- one\n- filed while editing\n")

    def test_a_save_from_the_current_document_lands(self):
        self.doc.write_text("- one\n")
        self.assertEqual(self.save(text="- two\n", base="- one\n"), 200)
        self.assertEqual(self.save(text="- three\n"), 200)
        self.assertEqual(self.doc.read_text(), "- three\n")
