"""The albums, their folders, and one sync of one album.

What is on disk is only ever touched by name from this app's own record
(`/data/albums/<id>.json`): a file somebody else put in the folder is never
renamed, replaced or removed. Three rules guard the pictures:

* a photo counts as gone from the album only after two whole reads in a row
  without it, because a read can come up short;
* an album that suddenly reads as empty changes nothing;
* nothing is deleted at once: it goes to `media/bruh-photos/.removed` and
  stays there for 30 days.
"""
from __future__ import annotations

import asyncio
import hashlib
import heapq
import logging
import os
import re
import shutil
import tempfile
import time
import uuid
from datetime import datetime, timezone

import sources
from sources import Item, SourceError
from store import read_json, write_json

_LOG = logging.getLogger("photos")

HOME = "bruh-photos"
TRASH = ".removed"
TRASH_DAYS = 30
MIN_FREE = 2 * 1024 ** 3        # Home Assistant itself stops working on a full disk
MAX_FILE = 8 * 1024 ** 3
AT_ONCE = 3
GIVE_UP_AFTER = 6               # downloads that failed in a row
EVERY = (1, 6, 24, 0)           # hours; 0 is only when asked
NEWEST = (0, 50, 100, 250, 500, 1000)
MAX_ALBUMS = 50
RETRY_S = 3600
PART = ".bruh-photos-"
KINDS = {
    "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif", "image/heic": "heic",
    "image/heif": "heif", "image/avif": "avif", "video/mp4": "mp4", "video/quicktime": "mov", "video/webm": "webm",
    "video/3gpp": "3gp",
}
BY_ENDING = {"jpg": "jpg", "jpeg": "jpg", "png": "png", "heic": "heic", "webp": "webp", "gif": "gif",
             "mp4": "mp4", "mov": "mov", "m4v": "mp4"}


class Refused(Exception):
    """Something asked for cannot be done; the message is for the person."""


async def in_thread(fn, *args, **kw):
    """`asyncio.to_thread`, but a cancel waits for the thread: one still
    writing to a file this has closed would write into the next one opened."""
    work = asyncio.ensure_future(asyncio.to_thread(fn, *args, **kw))
    try:
        return await asyncio.shield(work)
    except asyncio.CancelledError:
        await asyncio.wait([work])
        raise


def stem(item: Item) -> str:
    """The file's name: when it was taken, where it was taken, and its own id."""
    when = datetime.fromtimestamp(max(0, item.taken + item.offset) / 1000, tz=timezone.utc)
    return f"{when:%Y-%m-%d_%H-%M-%S}_{hashlib.sha256(item.key.encode()).hexdigest()[:10]}"


def tidy_folder(text) -> str:
    """A folder inside the media folder, as `a/b`, or a Refused."""
    parts = [" ".join(p.split()) for p in str(text or "").replace("\\", "/").split("/")]
    parts = [p for p in parts if p]
    if parts and parts[0] == "media":
        parts = parts[1:]
    if not parts:
        raise Refused("Name a folder for the photos.")
    if len(parts) > 6 or any(len(p.encode()) > 100 for p in parts):
        raise Refused("That folder's name is too long.")
    if any(p.startswith(".") or re.search(r'[\x00-\x1f<>:"|?*]', p) for p in parts):
        raise Refused('A folder\'s name cannot start with a dot or hold any of < > : " | ? *')
    return "/".join(parts)


def suggest_folder(title: str, taken: set[str]) -> str:
    name = re.sub(r'[\x00-\x1f<>:"|?*/\\]+', " ", title)
    name = " ".join(name.split()).strip(". ")[:60].strip() or "Album"
    folder, n = f"{HOME}/{name}", 2
    while folder.lower() in taken:
        folder, n = f"{HOME}/{name} {n}", n + 1
    return folder


def _ending(resp) -> str:
    kind = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if kind in KINDS:
        return KINDS[kind]
    if kind in ("application/octet-stream", "binary/octet-stream", ""):
        ending = resp.url.path.rsplit(".", 1)[-1].lower()
        if ending in BY_ENDING:
            return BY_ENDING[ending]
    raise SourceError(f"it is not a picture or a video ({kind[:40] or 'no type'})")


class Albums:
    def __init__(self, data: str, media: str, session=None):
        self.data, self.media, self.session = data, os.path.realpath(media), session
        self.list_file = os.path.join(data, "albums.json")
        self.albums: dict[str, dict] = {a["id"]: a for a in read_json(self.list_file, [])
                                        if isinstance(a, dict) and a.get("id")}
        self.items: dict[str, dict] = {i: read_json(self._items_file(i), {}) for i in self.albums}
        self.doing: dict[str, dict] = {}        # what a running sync says of itself
        self.asked: set[str] = set()            # waiting for their turn
        self.one = asyncio.Lock()
        self.tasks: dict[str, asyncio.Task] = {}

    # -- where things are --

    def _items_file(self, album_id: str) -> str:
        return os.path.join(self.data, "albums", f"{album_id}.json")

    def path(self, folder: str, name: str = "") -> str:
        """Inside the media folder, links followed, or a Refused."""
        full = os.path.join(self.media, folder, name) if name else os.path.join(self.media, folder)
        real = os.path.realpath(full)
        if real == self.media or not real.startswith(self.media + os.sep):
            raise Refused("That folder is not inside Home Assistant's media folder.")
        return full

    def get(self, album_id: str) -> dict:
        if album_id not in self.albums:
            raise Refused("There is no such album.")
        return self.albums[album_id]

    def find(self, said) -> dict:
        """The album a person means: its id, its name or part of its name."""
        said = " ".join(str(said or "").split())
        if said in self.albums:
            return self.albums[said]
        low, every = said.casefold(), list(self.albums.values())
        hits = ([a for a in every if a["name"].casefold() == low]
                or [a for a in every if low and low in a["name"].casefold()])
        if len(hits) == 1:
            return hits[0]
        if not every:
            raise Refused("There are no albums yet.")
        names = ", ".join(a["name"] for a in hits or every)
        raise Refused(f"Which album: {names}?" if hits else f"There is no album called that. There is {names}.")

    def _place(self, album: dict) -> str:
        """An album as the log calls it. brAIn's development loop can send
        a log's errors, with the lines around them, out of the house, so no
        album's name or folder is written there."""
        return f"Album {list(self.albums).index(album['id']) + 1}" if album["id"] in self.albums else "An album"

    def save(self, album_id: str = "") -> None:
        if album_id:
            write_json(self._items_file(album_id), self.items[album_id])
        write_json(self.list_file, list(self.albums.values()))

    def folders(self, but: str = "") -> set[str]:
        return {a["folder"].lower() for a in self.albums.values() if a["id"] != but}

    # -- changing the list --

    def settings(self, data: dict, now: dict | None = None) -> dict:
        now = now or {}
        out = {"name": " ".join(str(data.get("name", now.get("name", ""))).split())[:60],
               "folder": tidy_folder(data.get("folder", now.get("folder"))),
               "size": data.get("size", now.get("size", "original")),
               "videos": bool(data.get("videos", now.get("videos", False))),
               "newest": data.get("newest", now.get("newest", 0)),
               "every": data.get("every", now.get("every", 6)),
               "leaving": data.get("leaving", now.get("leaving", "remove"))}
        if (out["size"] not in sources.SIZES or out["newest"] not in NEWEST or out["every"] not in EVERY
                or out["leaving"] not in ("remove", "keep")):
            raise Refused("One of the settings is not a choice BRUH Photos has.")
        if not out["name"]:
            raise Refused("Give the album a name.")
        if out["folder"].lower() in self.folders(now.get("id", "")):
            raise Refused("Another album already uses that folder. Give each album its own.")
        self.path(out["folder"])
        return out

    def add(self, link: str, data: dict) -> dict:
        kind, link = sources.parse_link(link)
        if any(a["link"] == link for a in self.albums.values()):
            raise Refused("That album is already here.")
        if len(self.albums) >= MAX_ALBUMS:
            raise Refused(f"BRUH Photos holds {MAX_ALBUMS} albums.")
        album = {"id": uuid.uuid4().hex[:10], "link": link, "kind": kind, "added": time.time(),
                 **self.settings(data)}
        self.albums[album["id"]] = album
        self.items[album["id"]] = {}
        self.save(album["id"])
        return album

    async def change(self, album_id: str, data: dict) -> dict:
        """New settings, now: a sync of it that is running is stopped first."""
        album = self.get(album_id)
        new = self.settings(data, album)
        await self.stop(album_id)
        if new["folder"] != album["folder"]:
            await in_thread(self._move, album_id, album["folder"], new["folder"])
        album.update(new)
        self.save()
        return album

    async def stop(self, album_id: str) -> None:
        task = self.tasks.get(album_id)
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def _move(self, album_id: str, old: str, new: str) -> None:
        try:
            os.makedirs(self.path(new), exist_ok=True)
            for row in self.items[album_id].values():
                was = self.path(old, row["file"])
                if os.path.exists(was):
                    shutil.move(was, self.path(new, row["file"]))
            self._drop_empty(old)
        except OSError as err:
            raise Refused(f"The photos could not be moved: {err.strerror or err}.") from err

    def _drop_empty(self, folder: str) -> None:
        try:
            os.rmdir(self.path(folder))         # only ever an empty one
        except OSError:
            pass

    async def remove(self, album_id: str, files: str) -> str:
        album = self.get(album_id)
        await self.stop(album_id)
        if files == "remove":
            await in_thread(self._bin, album, list(self.items[album_id]))
            await in_thread(self._drop_empty, album["folder"])
        self.albums.pop(album_id, None)
        self.items.pop(album_id, None)
        self.save()
        try:
            os.unlink(self._items_file(album_id))
        except OSError:
            pass
        await in_thread(shutil.rmtree, os.path.join(self.data, "thumbs", album_id), ignore_errors=True)
        return album["name"]

    # -- removing files --

    def _bin(self, album: dict, keys: list[str]) -> int:
        """These files out of the folder and into .removed. How many went."""
        rows, went = self.items[album["id"]], 0
        there = os.path.join(self.media, HOME, TRASH, album["folder"].replace("/", " - "))
        for key in keys:
            path = self.path(album["folder"], rows[key]["file"])
            if os.path.lexists(path):
                os.makedirs(there, exist_ok=True)
                to = os.path.join(there, rows[key]["file"])
                shutil.move(path, to)
                os.utime(to)                    # its 30 days start now
                went += 1
            rows.pop(key)
        return went

    def empty_trash(self) -> None:
        top = os.path.join(self.media, HOME, TRASH)
        old = time.time() - TRASH_DAYS * 86400
        for root, _dirs, files in os.walk(top, topdown=False):
            for name in files:
                path = os.path.join(root, name)
                try:
                    if os.lstat(path).st_mtime < old:
                        os.unlink(path)
                except OSError:
                    pass
            try:
                os.rmdir(root)
            except OSError:
                pass

    # -- one sync --

    def due(self, now: float) -> list[str]:
        out = []
        for album in self.albums.values():
            tried = album.get("tried") or 0
            wait = album["every"] * 3600
            if not tried or (wait and now - tried >= (min(wait, RETRY_S) if album.get("problem") else wait)):
                out.append(album["id"])
        return out

    def start(self, album_id: str) -> bool:
        """A sync of this album, in its turn. False when one is on its way."""
        self.get(album_id)
        if album_id in self.tasks:
            return False
        self.asked.add(album_id)
        task = self.tasks[album_id] = asyncio.create_task(self._turn(album_id))

        def ended(_task) -> None:
            self.tasks.pop(album_id, None)
            self.asked.discard(album_id)

        task.add_done_callback(ended)
        return True

    async def _turn(self, album_id: str) -> None:
        async with self.one:
            self.asked.discard(album_id)
            album = self.albums.get(album_id)
            if not album:
                return
            self.doing[album_id] = {"text": "Reading the album"}
            album["tried"] = time.time()
            problem = ""
            try:
                problem = await self.sync(album)
            except (SourceError, Refused) as err:
                problem = str(err)
            except OSError as err:
                problem = f"The photos could not be saved in media/{album['folder']}: {err.strerror or err}."
            except Exception:  # noqa: BLE001 - the page needs a sentence, the log the trace
                _LOG.exception("%s: the sync failed", self._place(album))
                problem = "Something went wrong. The app's log says what."
            finally:
                self.doing.pop(album_id, None)
            if problem:
                if not album.get("problem"):
                    album["problem_since"] = time.time()
                _LOG.warning("%s: %s", self._place(album), problem.replace(album["folder"], "(its folder)"))
            else:
                album["synced"] = time.time()
                album.pop("problem_since", None)
            album["problem"] = problem
            self.save(album_id)

    async def sync(self, album: dict) -> str:
        """Make the folder match the album. "" or what went wrong."""
        have = self.items[album["id"]]
        found = await sources.read(self.session, album["link"])
        if not found.items and have:
            return ("The album reads as empty, so no photo was removed. "
                    "If it really is empty, remove the album here.")
        items = [i for i in found.items if album["videos"] or not i.video]
        items.sort(key=lambda i: (i.taken, i.key), reverse=True)
        if album["newest"]:
            items = items[:album["newest"]]
        folder = self.path(album["folder"])
        await in_thread(os.makedirs, folder, exist_ok=True)
        need = await in_thread(self._missing, album, items)
        added, failed, stopped = await self._download(album, need)
        gone = await in_thread(self._leave, album, found, {i.key for i in items})
        album["last"] = {"added": added, "removed": gone, "at": time.time()}
        if added or gone:
            _LOG.info("%s: %d added, %d removed, %d in its folder", self._place(album), added, gone, len(have))
        if stopped:
            return stopped
        if failed:
            many = f"{len(failed)} of {len(items)} photos" if len(failed) > 1 else "One photo"
            return f"{many} did not download: {failed[0]}. The next sync tries again."
        if not found.whole:
            return "The album did not send its whole list, so nothing was removed. The next sync tries again."
        return ""

    def _missing(self, album: dict, items: list[Item]) -> list[Item]:
        """What has to be downloaded. Files from an earlier install, whose
        record is lost, are taken back by their names."""
        have, folder = self.items[album["id"]], self.path(album["folder"])
        there = {}
        for entry in os.scandir(folder):
            if entry.name.startswith(PART):
                os.unlink(entry.path)           # half a download, from a stop
            elif entry.is_file(follow_symlinks=False):
                there[entry.name] = entry.stat().st_size
        by_stem = {name.rsplit(".", 1)[0]: name for name in there}
        for key in [k for k, row in have.items() if row["file"] not in there]:
            have.pop(key)
        need = []
        for item in items:
            row = have.get(item.key)
            name = by_stem.get(stem(item))
            if row is None and name:
                have[item.key] = self._row(item, name, there[name], album["size"])
            elif row is None or row["rev"] != item.rev or (row["size"] != album["size"] and not item.video):
                need.append(item)
        return need

    @staticmethod
    def _row(item: Item, name: str, size: int, wanted: str) -> dict:
        return {"file": name, "bytes": size, "taken": item.taken, "rev": item.rev, "size": wanted,
                "video": item.video}

    async def _download(self, album: dict, need: list[Item]) -> tuple[int, list[str], str]:
        have, added, failed, row_of_failures = self.items[album["id"]], 0, [], 0
        doing = self.doing.setdefault(album["id"], {})
        for start in range(0, len(need), sources.BATCH):
            batch = need[start:start + sources.BATCH]
            free = (await in_thread(shutil.disk_usage, self.path(album["folder"]))).free
            if free < MIN_FREE:
                return added, failed, (f"Only {free / 1024 ** 3:.1f} GB is free, so downloading stopped at "
                                       f"{start} of {len(need)} new photos. Choose fewer photos or a smaller size.")
            where = await sources.addresses(self.session, album["link"], batch, album["size"])
            gate = asyncio.Semaphore(AT_ONCE)

            async def one(item: Item):
                async with gate:
                    if item.key not in where:
                        raise SourceError("the album lists it without a file")
                    return await self._save(album, item, where[item.key])

            doing.update(text="Saving photos", done=start, total=len(need))
            tasks = [asyncio.ensure_future(one(i)) for i in batch]
            try:
                for item, task in zip(batch, tasks):
                    try:
                        have[item.key] = await task
                        added, row_of_failures = added + 1, 0
                    except sources.Busy as err:
                        return added, failed, str(err)
                    except SourceError as err:
                        failed.append(str(err).rstrip("."))
                        row_of_failures += 1
                        if row_of_failures >= GIVE_UP_AFTER:
                            return added, failed, f"Downloads keep failing: {failed[-1]}. The next sync tries again."
                    doing["done"] += 1
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                await in_thread(self.save, album["id"])
        return added, failed, ""

    async def _save(self, album: dict, item: Item, url: str) -> dict:
        """One file, whole or not at all."""
        folder = self.path(album["folder"])
        resp = await sources.fetch(self.session, album["link"], url)
        fd, scratch = -1, ""
        try:
            name = f"{stem(item)}.{_ending(resp)}"
            want = resp.content_length
            fd, scratch = await in_thread(tempfile.mkstemp, prefix=PART, dir=folder)
            size = 0
            try:
                async for chunk in resp.content.iter_chunked(1 << 20):
                    size += len(chunk)
                    if size > MAX_FILE:
                        raise SourceError("it is larger than 8 GB")
                    await in_thread(os.write, fd, chunk)
            except (sources.aiohttp.ClientError, asyncio.TimeoutError) as err:
                raise SourceError("the download broke off") from err
            if not size or (want is not None and size != want):
                raise SourceError("the download broke off")
            await in_thread(self._keep, fd, scratch, os.path.join(folder, name), item.taken)
            fd, scratch = -1, ""
        finally:
            resp.release()
            if fd >= 0:
                os.close(fd)
            if scratch and os.path.exists(scratch):
                os.unlink(scratch)
        old = self.items[album["id"]].get(item.key)
        if old and old["file"] != name:         # a new kind of file for the same photo
            try:
                os.unlink(self.path(album["folder"], old["file"]))
            except OSError:
                pass
        return self._row(item, name, size, album["size"])

    @staticmethod
    def _keep(fd: int, scratch: str, path: str, taken: int) -> None:
        os.fsync(fd)
        os.close(fd)
        os.chmod(scratch, 0o644)
        if taken > 0:
            os.utime(scratch, (taken / 1000, taken / 1000))
        os.replace(scratch, path)

    def _leave(self, album: dict, found: sources.Album, wanted: set[str]) -> int:
        """What is no longer in the album, or no longer asked for."""
        have, listed = self.items[album["id"]], {i.key for i in found.items}
        going = []
        for key, row in have.items():
            if key in listed:
                row.pop("gone", None)
                if key not in wanted:
                    going.append(key)
            elif found.whole:
                row["gone"] = row.get("gone", 0) + 1
                if row["gone"] >= 2:
                    going.append(key)
        return self._bin(album, going) if album["leaving"] == "remove" else 0

    # -- what the page and Home Assistant are told --

    def describe(self, album: dict) -> dict:
        rows = self.items[album["id"]]
        out = {k: album.get(k) for k in ("id", "name", "link", "kind", "folder", "size", "videos", "newest", "every",
                                         "leaving", "tried", "synced", "problem", "problem_since", "last")}
        videos = sum(1 for r in rows.values() if r["video"])
        newest = heapq.nlargest(8, (r for r in rows.values() if not r["video"]), key=lambda r: r["taken"])
        out.update(photo_count=len(rows) - videos, video_count=videos, bytes=sum(r["bytes"] for r in rows.values()),
                   latest=[r["file"] for r in newest],
                   next=(album["tried"] + (min(album["every"] * 3600, RETRY_S) if album.get("problem")
                                           else album["every"] * 3600)
                         if album.get("tried") and album["every"] else None),
                   doing=self.doing.get(album["id"]) or ({"text": "Waiting its turn"}
                                                         if album["id"] in self.asked else None))
        return out

    async def close(self) -> None:
        for album_id in list(self.tasks):
            await self.stop(album_id)
        for album_id in self.albums:
            self.save(album_id)
