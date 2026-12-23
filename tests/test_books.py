#!/usr/bin/env python3
"""BRUH Books: the things that must hold on a port anyone at home can reach.

* The published port reads; only Home Assistant's ingress proxy changes the
  library (`manage_from_network` aside).
* A book's files are served from its own folder and nowhere else.
* An archive cannot write outside the book being built, whatever its
  book.json names.
* A chapter's text reaches the page with nothing in it that runs.
* A video's page turns are found where the picture changes for good, not
  where it merely moves.
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import numpy as np
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image

PANEL = Path(__file__).resolve().parent.parent / "bruh-books" / "panel"
# The panel's modules have plain names (server, library, ingest) that other
# add-ons' panels also use: they are imported from its folder and then kept
# out of the way of any other test's imports.
_NAMES = ("server", "library", "ingest", "texts", "pagebreaks")
_before = {name: sys.modules.pop(name, None) for name in _NAMES}
sys.path.insert(0, str(PANEL))
try:
    import ingest
    import pagebreaks
    import server
    import texts
finally:
    sys.path.remove(str(PANEL))
    for name in _NAMES:
        sys.modules[f"books_{name}"] = sys.modules.pop(name)
        if _before[name] is not None:
            sys.modules[name] = _before[name]


def picture(colour=(200, 40, 40)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (60, 80), colour).save(out, "JPEG")
    return out.getvalue()


def archive(members: dict) -> str:
    handle, path = tempfile.mkstemp(suffix=".bruhbook")
    os.close(handle)
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return path


class Shelf(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "library")
        self.app = server.make_app(self.root, os.path.join(self.tmp.name, "data"), False)
        # No inbox loop in a test: nothing here waits on the clock.
        with mock.patch.object(server, "watch_inbox", new=lambda app: asyncio.sleep(0)):
            self.client = TestClient(TestServer(self.app))
            await self.client.start_server()
        self.library = self.app["library"]

    async def asyncTearDown(self):
        await self.client.close()
        self.tmp.cleanup()

    async def add(self, members: dict) -> dict:
        path = archive(members)
        try:
            return await ingest.ingest(self.library, path, "Test.bruhbook", lambda message: None)
        finally:
            os.unlink(path)

    async def a_book(self) -> dict:
        return await self.add({
            "book.json": json.dumps({"kind": "pages", "title": "A Book", "pages": ["one.jpg"]}),
            "one.jpg": picture()})

    # -- who may change the library ------------------------------------------

    async def test_the_port_reads_and_does_not_change_the_library(self):
        book = await self.a_book()
        with mock.patch.object(server, "INGRESS_PEERS", set()):       # a tablet, not the sidebar
            listing = await (await self.client.get("/api/library")).json()
            self.assertFalse(listing["can_manage"])
            self.assertEqual([b["id"] for b in listing["books"]], [book["id"]])
            for method, path in (("DELETE", f"/api/manage/books/{book['id']}"),
                                 ("POST", f"/api/manage/books/{book['id']}"),
                                 ("POST", "/api/manage/upload?id=0123456789abcdef&name=x.pdf&offset=0&total=4"),
                                 ("GET", "/api/manage/jobs"),
                                 ("POST", "/api/manage/removed/a-book.1")):
                answer = await self.client.request(method, path, data=b"%PDF")
                self.assertEqual(answer.status, 403, path)
            saved = await self.client.post(f"/api/progress/{book['id']}",
                                           json={"frac": 0.5, "pos": {"page": 3}})
            self.assertEqual(saved.status, 200)
        self.assertIn(book["id"], self.library.books)
        self.assertEqual(self.library.progress[book["id"]]["pos"], {"page": 3.0})

    async def test_a_reading_position_cannot_break_the_shelf(self):
        # Python writes NaN and Infinity into JSON and a browser refuses the
        # whole listing that holds one: this port has no sign-in.
        book = await self.a_book()
        with mock.patch.object(server, "INGRESS_PEERS", set()):
            for position in ('{"page": NaN}', '{"t": Infinity}', '{"page": 1' + "0" * 400 + "}"):
                for fraction in ("0.5", "NaN", "1" + "0" * 400):
                    saved = await self.client.post(
                        f"/api/progress/{book['id']}",
                        data='{"frac": %s, "pos": %s}' % (fraction, position))
                    self.assertEqual(saved.status, 200)
                    listing = await (await self.client.get("/api/library")).text()
                    json.loads(listing, parse_constant=self.fail)
        self.assertEqual(self.library.progress[book["id"]]["pos"], {})

    async def test_the_sidebar_may_and_a_removed_book_is_kept_in_the_trash(self):
        book = await self.a_book()
        gone = await self.client.delete(f"/api/manage/books/{book['id']}")   # loopback: an ingress peer
        self.assertEqual(gone.status, 200)
        self.assertNotIn(book["id"], self.library.books)
        kept = os.listdir(os.path.join(self.root, ".trash"))
        self.assertEqual(len(kept), 1)
        self.assertTrue(os.path.exists(os.path.join(self.root, ".trash", kept[0], "pages", "001.jpg")))

    async def test_a_dropped_file_outlives_the_app_stopping_while_it_is_read(self):
        # It may be the only copy. The next start puts it back in the inbox.
        dropped = os.path.join(self.root, ".incoming", "in-0123abcd-Film.mp4")
        with open(dropped, "wb") as fh:
            fh.write(b"film")
        reading = asyncio.Event()

        async def slow(*_):
            reading.set()
            await asyncio.Event().wait()

        with mock.patch.object(ingest, "ingest", slow):
            self.app["jobs"].start(dropped, "Film.mp4", on_fail=lambda: None)
            await reading.wait()
            stopped = list(self.app["jobs"].tasks)
            for task in stopped:
                task.cancel()
            await asyncio.gather(*stopped, return_exceptions=True)
        self.assertTrue(os.path.exists(dropped))

    async def test_the_owners_switch_opens_the_port(self):
        self.app["settings"]["manage_from_network"] = True
        with mock.patch.object(server, "INGRESS_PEERS", set()):
            self.assertEqual((await self.client.get("/api/manage/jobs")).status, 200)

    # -- a book's files stay a book's files ----------------------------------

    async def test_only_a_books_own_media_is_served(self):
        book = await self.a_book()
        secret = os.path.join(self.tmp.name, "secret.jpg")
        with open(secret, "wb") as fh:
            fh.write(picture())
        os.symlink(secret, os.path.join(self.root, book["id"], "pages", "link.jpg"))
        self.assertEqual((await self.client.get(f"/books/{book['id']}/pages/001.jpg")).status, 200)
        for path in (f"/books/{book['id']}/book.json",                 # not a type a reader fetches
                     f"/books/{book['id']}/pages/link.jpg",            # a link out of the folder
                     f"/books/{book['id']}/%2e%2e/%2e%2e/secret.jpg",
                     "/books/.trash/x/pages/001.jpg"):
            self.assertEqual((await self.client.get(path)).status, 404, path)

    # -- an archive cannot reach outside the book ------------------------------

    async def test_a_book_json_cannot_name_a_file_outside_the_archive(self):
        outside = os.path.join(self.tmp.name, "outside.jpg")
        with open(outside, "wb") as fh:
            fh.write(picture())
        for wanted in ("../outside.jpg", outside, "..\\outside.jpg"):
            with self.assertRaises(ingest.IngestError):
                await self.add({"book.json": json.dumps(
                    {"kind": "pages", "title": "Sly", "pages": [wanted]}), "one.jpg": picture()})
        self.assertEqual(self.library.books, {})
        self.assertEqual(os.listdir(os.path.join(self.root, ".work")), [])

    async def test_member_names_are_never_used_as_paths(self):
        path = archive({"../../escaped.jpg": picture(), "/abs.jpg": picture((0, 0, 200))})
        try:
            book = await ingest.ingest(self.library, path, "Comic.cbz", lambda message: None)
        finally:
            os.unlink(path)
        self.assertEqual([p["image"] for p in book["pages"]], ["pages/001.jpg", "pages/002.jpg"])
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "escaped.jpg")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "escaped.jpg")))

    async def test_what_is_not_a_book_is_refused(self):
        handle, path = tempfile.mkstemp(suffix=".exe")
        os.close(handle)
        try:
            with self.assertRaises(ingest.IngestError):
                await ingest.ingest(self.library, path, "setup.exe", lambda message: None)
        finally:
            os.unlink(path)


class Words(unittest.TestCase):
    def test_a_chapter_keeps_its_words_and_loses_what_runs(self):
        dirty = ('<h1 onclick="steal()">One</h1><script>steal()</script>'
                 '<p style="position:fixed" class="lead x&quot;y">Hello <b>there</b></p>'
                 '<img src="https://evil.example/pixel.gif" onerror="steal()">'
                 '<a href="javascript:steal()">link</a><iframe src="//evil.example"></iframe>'
                 '<svg><script>steal()</script></svg><p>Unclosed')
        clean, words = texts.clean_html(dirty)
        for bad in ("script", "steal", "onclick", "onerror", "style=", "javascript", "iframe",
                    "evil.example", "href", "<img", "svg"):
            self.assertNotIn(bad, clean)
        self.assertIn("<h1>One</h1>", clean)
        self.assertIn("Hello <b>there</b>", clean)
        self.assertTrue(clean.endswith("</p>"))
        self.assertEqual(words, 5)

    def test_an_image_is_kept_only_when_the_ingest_saved_it(self):
        clean, _ = texts.clean_html('<img src="a.png" alt="A&quot;"><img src="b.png">',
                                    lambda src: "images/001.jpg" if src == "a.png" else None)
        self.assertEqual(clean, '<img src="images/001.jpg" alt="A&quot;">')


class PageTurns(unittest.TestCase):
    """Frames shaped like a living picture book: paintings that drift and
    sparkle, a flash of something big mid-page, and a wipe to the next."""

    FPS = pagebreaks.FPS

    def book(self, lengths, flash=True):
        rng = np.random.default_rng(7)
        # A painting is areas of colour, not noise: blocks 12 pixels wide.
        paintings = [np.kron(rng.integers(20, 235, (pagebreaks.HEIGHT // 9, pagebreaks.WIDTH // 12)),
                             np.ones((9, 12))).astype(np.uint8) for _ in lengths]
        frames, turns, clock = [], [], 0.0
        turn_frames = int(0.9 * self.FPS)
        for index, seconds in enumerate(lengths):
            count = int(seconds * self.FPS)
            for step in range(count):
                frame = np.roll(paintings[index], step // 12, axis=1).astype(np.int16)   # a slow drift
                frame += rng.integers(-6, 6, frame.shape)                                # snow
                if flash and count // 2 <= step < count // 2 + 4:
                    frame[10:40, 20:70] += 120                                           # FWOOMP
                left = count - step
                if left <= turn_frames and index + 1 < len(lengths):
                    cut = int(pagebreaks.WIDTH * left / turn_frames)
                    frame[:, cut:] = paintings[index + 1][:, cut:]
                frames.append(np.clip(frame, 0, 255).astype(np.uint8))
            clock += seconds
            if index + 1 < len(lengths):
                turns.append(clock - (turn_frames - 1) / self.FPS)     # the first frame that shows it
        return np.array(frames), turns

    def test_every_turn_is_found_and_a_flash_is_not_one(self):
        frames, turns = self.book([16, 19, 15, 22, 17, 14])
        found = pagebreaks.find_breaks(frames)
        self.assertEqual(len(found), len(turns), found)
        for got, want in zip(found, turns):
            # Stopping late would show the next page; a little early is fine.
            self.assertLess(got, want)
            self.assertGreater(got, want - 0.7)

    def test_one_painting_has_no_turns(self):
        frames, _ = self.book([40])
        self.assertEqual(pagebreaks.find_breaks(frames), [])

    def test_a_short_opening_joins_the_first_page_and_a_short_ending_the_last(self):
        pages = pagebreaks.pages_from_breaks([4.1, 21.0, 40.0, 58.0], 61.0)
        self.assertEqual([p["start"] for p in pages], [0.0, 21.0, 40.0])
        self.assertEqual(pages[-1]["end"], 61.0)

    def test_pages_given_by_hand_are_put_in_order_inside_the_video(self):
        pages = pagebreaks.clean_pages([30, "x", 10, -4, 500, 10], 60.0)
        self.assertEqual([(p["start"], p["end"]) for p in pages],
                         [(0.0, 10.0), (10.0, 30.0), (30.0, 60.0)])


if __name__ == "__main__":
    unittest.main()
