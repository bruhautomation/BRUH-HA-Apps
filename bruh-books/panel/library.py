"""The shelf: every book is a folder with a `book.json` in the library folder.

    /media/bruh-books/
        gus-brings-the-snow/      one book
            book.json             what it is and what it is made of
            cover.jpg
            video.mp4 | pages/001.jpg … | chapters/001.html …
        .incoming/                uploads in flight
        .work/                    a book being built (renamed in when whole)
        .trash/                   removed books, kept 30 days
        could-not-read/           dropped files that could not be made a book
        Anything.pdf              a loose file here is the inbox: it becomes
                                  a book on the next look

The library folder is the truth: copying a book's folder in or out by hand
adds or removes it. What a house has read lives apart, in /data.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
import unicodedata

KINDS = ("video", "pages", "novel")
SHELVES = ("kids", "grownups")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")
TRASH_DAYS = 30
HIDDEN = (".incoming", ".work", ".trash")
FAILED_DIR = "could-not-read"
_LOCK = threading.Lock()


def write_json(path: str, data) -> None:
    """Whole or not at all: a scratch file beside the target, then a rename."""
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    with _LOCK:
        fd, scratch = tempfile.mkstemp(prefix=".tmp-", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=1, ensure_ascii=False)
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(scratch, 0o644)
            os.replace(scratch, path)
        except BaseException:
            try:
                os.unlink(scratch)
            except OSError:
                pass
            raise


def read_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return default
    return data if isinstance(data, type(default)) else default


def slug(text: str, fallback: str = "book") -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    plain = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:60].strip("-")
    return plain or fallback


def clean_text(value, limit: int = 200) -> str:
    text = "".join(ch for ch in str(value or "") if ch.isprintable())
    return " ".join(text.split())[:limit]


def guess_from_name(filename: str) -> dict:
    """Title, series and number from a file's name.

    "Blocktown Christmas 3 - The Sssilent Night Choir (phone).mp4" is book 3
    of "Blocktown Christmas", called "The Sssilent Night Choir".
    """
    stem = os.path.splitext(os.path.basename(filename))[0]
    stem = re.sub(r"\s*\((phone|small|mobile|hd|web)\)\s*$", "", stem, flags=re.I)
    stem = re.sub(r"[_]+", " ", stem).strip()
    match = re.match(r"^(?P<series>.+?)\s+(?:book\s+|#)?(?P<num>\d{1,3})\s*[-–—:]\s*(?P<title>.+)$",
                     stem, re.I)
    if match:
        return {"title": clean_text(match.group("title")),
                "series": clean_text(match.group("series")),
                "number": int(match.group("num"))}
    return {"title": clean_text(stem) or "Untitled", "series": "", "number": None}


class Library:
    def __init__(self, root: str, data_dir: str):
        self.root = root
        self.progress_path = os.path.join(data_dir, "progress.json")
        self.books: dict[str, dict] = {}
        self.rev = 1
        self.progress: dict = read_json(self.progress_path, {})
        self._progress_dirty = False
        for name in HIDDEN:
            os.makedirs(os.path.join(root, name), exist_ok=True)

    # -- where things are ---------------------------------------------------

    def dir_of(self, book_id: str) -> str:
        if not ID_RE.match(book_id or ""):
            raise KeyError(book_id)
        return os.path.join(self.root, book_id)

    def file_in(self, book_id: str, relative: str) -> str | None:
        """A file inside a book's folder, or None if the path leaves it."""
        base = os.path.realpath(self.dir_of(book_id))
        target = os.path.realpath(os.path.join(base, relative))
        if target != base and not target.startswith(base + os.sep):
            return None
        return target if os.path.isfile(target) else None

    def new_id(self, title: str) -> str:
        base = slug(title)
        candidate = base
        while os.path.exists(os.path.join(self.root, candidate)) or candidate in (FAILED_DIR,):
            candidate = f"{base[:52]}-{secrets.token_hex(2)}"
        return candidate

    def work_dir(self) -> str:
        return tempfile.mkdtemp(prefix="book-", dir=os.path.join(self.root, ".work"))

    # -- reading the shelf --------------------------------------------------

    def scan(self) -> None:
        found = {}
        try:
            names = sorted(os.listdir(self.root))
        except OSError:
            names = []
        for name in names:
            if not ID_RE.match(name):
                continue
            book = read_json(os.path.join(self.root, name, "book.json"), {})
            if book.get("kind") not in KINDS:
                continue
            book["id"] = name
            found[name] = self._normal(book)
        if found != self.books:
            self.books = found
            self.rev += 1

    @staticmethod
    def _normal(book: dict) -> dict:
        book["title"] = clean_text(book.get("title")) or "Untitled"
        book["author"] = clean_text(book.get("author"))
        book["series"] = clean_text(book.get("series"))
        number = book.get("number")
        book["number"] = number if isinstance(number, (int, float)) else None
        if book.get("shelf") not in SHELVES:
            book["shelf"] = "grownups" if book["kind"] == "novel" else "kids"
        book.setdefault("added", 0)
        return book

    def summary(self, book: dict) -> dict:
        out = {key: book.get(key) for key in
               ("id", "title", "author", "series", "number", "kind", "shelf", "added", "cover",
                "cover_w", "cover_h", "cover_from")}
        if book["kind"] == "video":
            video = book.get("video") or {}
            out["count"] = len(video.get("pages") or [])
            out["minutes"] = round((video.get("duration") or 0) / 60)
            if video.get("music"):
                out["music"] = {"under": video.get("music_under"),
                                "waiting": video.get("music_waiting")}
        elif book["kind"] == "pages":
            out["count"] = len(book.get("pages") or [])
        else:
            words = sum(c.get("words", 0) for c in book.get("chapters") or [])
            out["count"] = len(book.get("chapters") or [])
            out["minutes"] = round(words / 250)
        return out

    def listing(self) -> list[dict]:
        return [self.summary(book) for book in self.books.values()]

    # -- changing the shelf -------------------------------------------------

    def add(self, work: str, book: dict) -> dict:
        """Move a finished book out of .work and onto the shelf."""
        book_id = self.new_id(book.get("title") or "book")
        book = dict(book, id=book_id, format=1, added=int(time.time()))
        write_json(os.path.join(work, "book.json"), book)
        os.chmod(work, 0o755)
        os.replace(work, os.path.join(self.root, book_id))
        self.books[book_id] = self._normal(book)
        self.rev += 1
        return self.books[book_id]

    def save(self, book: dict) -> None:
        stored = {k: v for k, v in book.items()}
        write_json(os.path.join(self.dir_of(book["id"]), "book.json"), stored)
        self.books[book["id"]] = self._normal(stored)
        self.rev += 1

    def edit(self, book_id: str, changes: dict) -> dict:
        book = dict(self.books[book_id])
        if "title" in changes:
            book["title"] = clean_text(changes["title"]) or book["title"]
        for key in ("author", "series"):
            if key in changes:
                book[key] = clean_text(changes[key])
        if "number" in changes:
            try:
                book["number"] = None if changes["number"] in ("", None) else float(changes["number"])
                if book["number"] is not None and book["number"] == int(book["number"]):
                    book["number"] = int(book["number"])
            except (TypeError, ValueError):
                pass
        if changes.get("shelf") in SHELVES:
            book["shelf"] = changes["shelf"]
        self.save(book)
        return self.books[book_id]

    def remove(self, book_id: str) -> None:
        """To .trash, not gone: a slip of the finger costs nothing for 30 days."""
        source = self.dir_of(book_id)
        target = os.path.join(self.root, ".trash", f"{book_id}.{int(time.time())}")
        os.replace(source, target)
        os.utime(target, None)
        self.books.pop(book_id, None)
        self.progress.pop(book_id, None)
        self._progress_dirty = True
        self.rev += 1

    def empty_old_trash(self) -> None:
        trash = os.path.join(self.root, ".trash")
        cutoff = time.time() - TRASH_DAYS * 86400
        try:
            entries = os.listdir(trash)
        except OSError:
            return
        for name in entries:
            path = os.path.join(trash, name)
            try:
                if os.path.getmtime(path) < cutoff:
                    shutil.rmtree(path, ignore_errors=True)
            except OSError:
                continue

    # -- what has been read -------------------------------------------------

    def set_progress(self, book_id: str, data: dict) -> dict:
        if book_id not in self.books:
            raise KeyError(book_id)
        try:
            fraction = min(1.0, max(0.0, float(data.get("frac", 0))))
        except (TypeError, ValueError):
            fraction = 0.0
        entry = {"frac": round(fraction, 4), "done": bool(data.get("done")),
                 "at": int(time.time())}
        position = data.get("pos")
        if isinstance(position, dict):
            kept = {}
            for key in ("page", "chapter", "t", "frac"):
                value = position.get(key)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    kept[key] = round(float(value), 4)
            entry["pos"] = kept
        previous = self.progress.get(book_id) or {}
        entry["times"] = int(previous.get("times", 0)) + (
            1 if entry["done"] and not previous.get("done") else 0)
        self.progress[book_id] = entry
        self._progress_dirty = True
        return entry

    def clear_progress(self, book_id: str) -> None:
        if self.progress.pop(book_id, None) is not None:
            self._progress_dirty = True

    def flush_progress(self) -> None:
        if self._progress_dirty:
            self._progress_dirty = False
            write_json(self.progress_path, self.progress)
