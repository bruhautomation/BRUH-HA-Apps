"""Pictures attached to a chat message.

The page shrinks a photo or a screenshot in the browser and posts the
bytes; they are kept here under a name made from their own hash, and the
message then names them. `chat_session.send` puts each one in front of the
words as an image block, which is how Claude Code takes a picture over
stream-json.

What is kept here is a copy for the screen. The conversation's own record
is Claude Code's transcript, which holds the picture whole, so opening an
old conversation puts a missing copy back (`from_blocks`) and deleting one
takes its copies away (`forget`). The folder sits inside the chat's own
scrollback folder, which `config.yaml` already keeps out of backups.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import time
from pathlib import Path

import atomic_write

DIR = os.environ.get("BRAIN_CHAT_PICTURES", "") or os.path.join(
    os.environ.get("BRAIN_CHAT_TRANSCRIPT_DIR", "/data/chat"), "pictures")

MAX_PER_MESSAGE = 4
# The API refuses an image whose base64 is past 5 MB, which is 3.75 MB of
# picture. The page sends a few hundred KB, so this only meets a caller
# that is not the page.
MAX_BYTES = 3_500_000
KEEP_S = 30 * 24 * 3600
KEEP_BYTES = 100_000_000

TOO_BIG = "That picture is too big."
NOT_A_PICTURE = "That is not a picture brAIn can read. Use a JPEG, PNG, WebP or GIF."
GONE = "That picture is no longer here. Attach it again."
TOO_MANY = f"Attach at most {MAX_PER_MESSAGE} pictures to a message."

_ID_RE = re.compile(r"[0-9a-f]{32}")


def media_type(data: bytes) -> str | None:
    """The picture's type by its first bytes, or None when it is not one."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _path(picture: str) -> Path | None:
    if not isinstance(picture, str) or not _ID_RE.fullmatch(picture):
        return None
    return Path(DIR) / picture


def save(data: bytes) -> str:
    """Keep one picture and return its id. ValueError says what is wrong."""
    if len(data) > MAX_BYTES:
        raise ValueError(TOO_BIG)
    if media_type(data) is None:
        raise ValueError(NOT_A_PICTURE)
    picture = hashlib.sha256(data).hexdigest()[:32]
    path = Path(DIR) / picture
    if path.is_file():
        os.utime(path)      # in use again: its 30 days start over
        return picture
    path.parent.mkdir(parents=True, exist_ok=True)
    _prune()
    atomic_write.write_bytes(path, data, mode=0o600)
    return picture


def load(picture: str) -> tuple[bytes, str] | None:
    """(bytes, media type), or None for a picture that is not here."""
    path = _path(picture)
    if path is None:
        return None
    try:
        data = path.read_bytes()
    except OSError:
        return None
    kind = media_type(data)
    return (data, kind) if kind else None


def wanted(value) -> list[str]:
    """The ids a message names, in order and once each."""
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError("pictures is a list of picture ids")
    ids = list(dict.fromkeys(value))
    if len(ids) > MAX_PER_MESSAGE:
        raise ValueError(TOO_MANY)
    return ids


def words_for(count: int) -> str:
    """What a message with pictures and no words says, so it has a title
    in the list and a turn in the transcript like any other."""
    return "Look at this picture." if count == 1 else "Look at these pictures."


def blocks(ids: list[str]) -> list[dict]:
    """The image blocks of a message. ValueError when one has gone, since a
    question about a picture is a different question without it."""
    out = []
    for picture in ids:
        got = load(picture)
        if got is None:
            raise ValueError(GONE)
        data, kind = got
        out.append({"type": "image", "source": {
            "type": "base64", "media_type": kind,
            "data": base64.b64encode(data).decode()}})
    return out


def _decoded(content) -> list[bytes]:
    out = []
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict) or block.get("type") != "image":
            continue
        source = block.get("source")
        if not isinstance(source, dict) or source.get("type") != "base64":
            continue
        try:
            out.append(base64.b64decode(source.get("data") or "", validate=True))
        except (binascii.Error, TypeError, ValueError):
            continue
    return out


def from_blocks(content) -> list[str]:
    """The ids of the pictures in a transcript message, each copy put back
    if it had been cleared."""
    out = []
    for data in _decoded(content):
        try:
            out.append(save(data))
        except (OSError, ValueError):
            continue
    return out


def forget(transcript: Path) -> None:
    """Drop the copies of every picture a deleted conversation holds. Undo
    needs nothing back from here: opening the chat again re-makes them."""
    try:
        with open(transcript, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if '"image"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                message = entry.get("message") if isinstance(entry, dict) else None
                content = message.get("content") if isinstance(message, dict) else None
                for data in _decoded(content):
                    name = hashlib.sha256(data).hexdigest()[:32]
                    (Path(DIR) / name).unlink(missing_ok=True)
    except OSError:
        return


def _prune() -> None:
    """Copies past their 30 days out, then the oldest past the size cap."""
    kept = []
    try:
        for path in Path(DIR).iterdir():
            if _ID_RE.fullmatch(path.name):
                stat = path.stat()
                kept.append((stat.st_mtime, stat.st_size, path))
    except OSError:
        return
    total = 0
    for mtime, size, path in sorted(kept, reverse=True):
        total += size
        if mtime + KEEP_S < time.time() or total > KEEP_BYTES:
            try:
                path.unlink()
            except OSError:
                # Another prune got to it first.
                pass
