"""BRUH Photos: what a sync may do to files.

It deletes, on a schedule, in a folder other things share. So: only its own
files, only after two whole reads without a photo, never on an empty read,
never at once, and never outside the media folder.
"""

import asyncio
import importlib
import os
import sys
import time
from pathlib import Path

import pytest

PANEL = Path(__file__).resolve().parent.parent / "bruh-photos" / "panel"
NAMES = ("sources", "store", "sync")


@pytest.fixture
def app(tmp_path, monkeypatch):
    before = {n: sys.modules.pop(n, None) for n in NAMES}
    monkeypatch.syspath_prepend(str(PANEL))
    sync, sources = importlib.import_module("sync"), importlib.import_module("sources")
    (tmp_path / "media").mkdir()

    class House:
        shared, whole, broken = [], True, set()

        def __init__(self):
            self.restart()

        def restart(self, data="data"):
            self.albums = sync.Albums(str(tmp_path / data), str(tmp_path / "media"))

        def add(self, **settings):
            self.album = self.albums.add("https://photos.app.goo.gl/abcdefgh",
                                         {"name": "Trip", "folder": "frames/trip", **settings})

        def sync(self):
            async def turn():
                self.albums.one = asyncio.Lock()
                self.albums.start(self.album["id"])
                await asyncio.gather(*self.albums.tasks.values())
            asyncio.run(turn())
            return self.album["problem"]

        def files(self, folder="frames/trip"):
            path = tmp_path / "media" / folder
            return {p.read_text() for p in path.iterdir()} if path.exists() else set()

    house = House()
    house.media, house.refused = tmp_path / "media", sync.Refused

    async def read(_session, _link):
        return sources.Album("Trip", [sources.Item(k, 1_600_000_000_000 + i * 1000, ref=k)
                                      for i, k in enumerate(house.shared)], house.whole)

    async def addresses(_session, _link, items, _size):
        return {i.key: i.ref for i in items}

    class Answer:
        headers = {"Content-Type": "image/jpeg"}

        def __init__(self, body):
            self.body, self.content, self.content_length = body, self, len(body)

        async def iter_chunked(self, _n):
            yield self.body

        def release(self):
            pass

    async def fetch(_session, _link, url):
        answer = Answer(url.encode())
        answer.content_length += url in house.broken
        return answer

    for name, fake in (("read", read), ("addresses", addresses), ("fetch", fetch)):
        monkeypatch.setattr(sources, name, fake)
    yield house
    for name in NAMES:
        sys.modules.pop(name, None)
        if before[name]:
            sys.modules[name] = before[name]


def test_a_photo_goes_after_two_whole_reads_and_waits_in_removed(app):
    app.shared = ["a", "b", "c"]
    app.add()
    (app.media / "frames/trip").mkdir(parents=True)
    (app.media / "frames/trip/mine.jpg").write_text("somebody else's")
    assert app.sync() == "" and app.files() == {"a", "b", "c", "somebody else's"}
    app.shared = ["a", "b"]
    app.whole = False
    for _ in range(3):
        assert "did not send its whole list" in app.sync()
    app.whole = True
    app.sync()
    assert "c" in app.files()
    app.sync()
    assert app.files() == {"a", "b", "somebody else's"}
    assert app.files("bruh-photos/.removed/frames - trip") == {"c"}

    app.albums.empty_trash()
    kept = next((app.media / "bruh-photos/.removed/frames - trip").iterdir())
    os.utime(kept, (time.time() - 31 * 86400,) * 2)
    app.albums.empty_trash()
    assert not (app.media / "bruh-photos/.removed").exists()


def test_an_album_that_reads_as_empty_removes_nothing(app):
    app.shared = ["a", "b"]
    app.add()
    app.sync()
    app.shared = []
    for _ in range(3):
        assert "reads as empty" in app.sync()
    assert app.files() == {"a", "b"}


def test_kept_photos_stay_and_removing_an_album_takes_only_its_own(app):
    app.shared = ["a", "b"]
    app.add(leaving="keep")
    app.sync()
    app.shared = ["b"]
    for _ in range(3):
        app.sync()
    assert app.files() == {"a", "b"}
    (app.media / "frames/trip/mine.jpg").write_text("mine")
    asyncio.run(app.albums.remove(app.album["id"], "remove"))
    assert app.files() == {"mine"}
    assert app.files("bruh-photos/.removed/frames - trip") == {"a", "b"}


def test_a_broken_download_leaves_no_file_and_a_reinstall_takes_its_files_back(app):
    app.shared, app.broken = ["a", "b"], {"b"}
    app.add()
    assert "One photo did not download" in app.sync() and app.files() == {"a"}
    app.broken = {"a", "b"}                 # "a" is not asked for again
    app.restart("data after a reinstall")
    app.add()
    app.sync()
    assert app.files() == {"a"} and app.album["last"]["added"] == 0


@pytest.mark.parametrize("folder", ["", "/", "media", "../config", "a/../../config", ".removed", "a/.git", "way/out",
                                    "way/out/further"])
def test_a_folder_stays_inside_media(app, folder):
    (app.media / "way").mkdir()
    (app.media / "way/out").symlink_to("/etc")
    with pytest.raises(app.refused):
        app.add(folder=folder)


@pytest.mark.parametrize("link", ["http://172.30.32.2/", "http://supervisor/addons", "file:///etc/passwd",
                                  "https://photos.app.goo.gl.evil.com/abcdefgh", "https://evil.com/?photos.google.com",
                                  "https://photos.google.com@evil.com/share/x?key=y"])
def test_only_googles_and_apples_addresses_are_asked(app, link):
    import sources
    with pytest.raises(sources.SourceError):
        sources.parse_link(link)
    assert not sources.allowed("google", link) and not sources.allowed("icloud", link)


def test_the_log_never_names_an_album(app, caplog):
    """brAIn's development loop can file a log's errors outside the house."""
    app.shared, app.broken = ["a", "b"], {"b"}
    app.add(name="Emma turns six", folder="frames/emma")
    with caplog.at_level("INFO", logger="photos"):
        app.sync()
        app.albums.path = lambda *_a: (_ for _ in ()).throw(OSError(5, "I/O error", "/media/frames/emma"))
        app.sync()
    assert "Album 1" in caplog.text and "emma" not in caplog.text.lower()
