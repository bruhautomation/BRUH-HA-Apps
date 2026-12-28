"""Models sent from a browser into the library, whatever their size.

The page sends a file in pieces (h_upload_piece); a script may post a whole
one (h_upload). Neither is held in memory, and the only limit is the room on
the disk (library.has_room).
"""
from __future__ import annotations

import asyncio
import os
import re
import uuid
from pathlib import Path

import library
from aiohttp import web

# The largest body read whole. An upload is not: it arrives as pieces of 8 MB
# (h_upload_piece) or is written to the disk as it comes (h_upload).
MAX_BODY = 64 * 1024 * 1024
# One piece is written at a time, and what the last uploads became, by the
# name they arrived under.
_PIECES = asyncio.Lock()
_UPLOADED: dict[str, str] = {}


def _err(message: str, status: int = 400) -> web.Response:
    return web.json_response({"ok": False, "error": message}, status=status)


async def h_upload(request):
    reader = await request.multipart()
    field = await reader.next()
    if field is None or field.name != "file":
        return _err("Send the file as multipart field 'file'.")
    try:
        name = library.safe_upload_name(field.filename)
    except ValueError as exc:
        return _err(str(exc))
    await asyncio.to_thread(library.ensure)
    # Under a name the list skips until it is whole: a connection that drops
    # half way left a broken model under the real one.
    part = library.ROOT / f"{library.UPLOADING}{uuid.uuid4().hex}"
    if not library.has_room(request.content_length or 0):
        return _err(library.NO_ROOM, 507)
    try:
        with open(part, "wb") as out:
            while chunk := await field.read_chunk(1 << 20):
                if not library.has_room(len(chunk)):
                    return _err(library.NO_ROOM, 507)
                await asyncio.to_thread(out.write, chunk)
        dest = library.unique(library.ROOT / name)
        os.replace(part, dest)
    finally:
        part.unlink(missing_ok=True)
    return web.json_response({"ok": True, "path": library.relative(dest)})


def _add_piece(part: Path, name: str, offset: int, total: int, body: bytes) -> dict:
    """Put one piece on the end of `part`; the last one makes it a model."""
    done = _UPLOADED.get(part.name)
    if done:
        # The page never heard that the last piece had arrived, and sent it again.
        return {"ok": True, "have": total, "path": done}
    have = part.stat().st_size if part.exists() else 0
    if offset != have:
        return {"ok": False, "error": "Out of step.", "have": have, "status": 409}
    if not body or have + len(body) > total:
        return {"ok": False, "error": "That piece does not fit the file it belongs to.", "status": 400}
    if not library.has_room(total - have):
        part.unlink(missing_ok=True)
        return {"ok": False, "error": library.NO_ROOM, "status": 507}
    with open(part, "ab") as out:
        out.write(body)
    have += len(body)
    if have < total:
        return {"ok": True, "have": have}
    dest = library.unique(library.ROOT / name)
    os.replace(part, dest)
    while len(_UPLOADED) >= 50:
        _UPLOADED.pop(next(iter(_UPLOADED)))
    _UPLOADED[part.name] = library.relative(dest)
    return {"ok": True, "have": have, "path": library.relative(dest)}


async def h_upload_piece(request):
    """One piece of a file, in order. The page sends a file this way because
    a proxy in front of Home Assistant may refuse one large body, and a
    connection that drops then costs one piece instead of the whole file."""
    query = request.query
    if not re.fullmatch(r"[a-f0-9]{32}", query.get("id", "")):
        return _err("That upload has no id.")
    try:
        name = library.safe_upload_name(query.get("name"))
    except ValueError as exc:
        return _err(str(exc))
    try:
        offset, total = int(query.get("offset", "")), int(query.get("total", ""))
    except ValueError:
        return _err("That upload's size is not a number.")
    if offset < 0 or total <= 0:
        return _err("That file is empty.")
    body = await request.read()
    async with _PIECES:
        await asyncio.to_thread(library.ensure)
        answer = await asyncio.to_thread(
            _add_piece, library.ROOT / f"{library.UPLOADING}{query['id']}", name, offset, total, body)
    return web.json_response(answer, status=answer.pop("status", 200))
