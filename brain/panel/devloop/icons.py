"""Home Assistant's own icons, for the pictures of the BRUH cards and Morph.

``<ha-icon icon="mdi:sofa">`` is Home Assistant's element: its frontend
defines it and reads the drawing from ``/static/mdi/``, some fifty files it
serves to anyone who opens its page. The harness page (`harness.py`) is not
Home Assistant's, so a room's title and a house's own card had a gap there
that the live page never had. This reads the same files from Home Assistant,
the address the dashboards are photographed at, for the names a page asks
for, and keeps what it found: a name keeps its drawing.
"""
from __future__ import annotations

import asyncio
import re

NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
FILE_RE = re.compile(r"^[A-Za-z0-9]{8,64}$")
MOST_NAMES = 300
MOST_KEPT = 4000
TIMEOUT_S = 8

_KEPT: dict[str, str] = {}
_ASKING = asyncio.Lock()


def wanted(raw: str) -> list[str]:
    """The icon names in a page's question, without what is no name."""
    return sorted({n for n in str(raw or "").split(",") if len(n) <= 64 and NAME_RE.match(n)})[:MOST_NAMES]


def file_of(name: str, parts) -> str:
    """The file an icon is in: they are in the order of the names, and each
    row says the first name of its file (Home Assistant's `findIconChunk`)."""
    found = ""
    for row in parts if isinstance(parts, list) else []:
        if row.get("start") and name < row["start"]:
            break
        found = str(row.get("file") or "")
    return found if FILE_RE.match(found) else ""


async def _json(session, url: str):
    async with session.get(url, ssl=False, allow_redirects=False) as resp:
        resp.raise_for_status()
        return await resp.json(content_type=None)


async def paths(names: list[str], base) -> dict[str, str]:
    """``{name: svg path}``; a name Home Assistant has no icon for is "".
    ``base`` is awaited for Home Assistant's address only when a name is not
    known yet. Raises when Home Assistant does not answer."""
    import aiohttp  # noqa: PLC0415

    async with _ASKING:
        new = [n for n in names if n not in _KEPT]
        if new:
            root = f"{await base()}/static/mdi/"
            files: dict[str, list[str]] = {}
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT_S)) as session:
                parts = (await _json(session, root + "iconMetadata.json"))["parts"]
                for n in new:
                    files.setdefault(file_of(n, parts), []).append(n)
                files.pop("", None)
                got = await asyncio.gather(*(_json(session, f"{root}{f}.json") for f in files))
            if len(_KEPT) > MOST_KEPT:
                _KEPT.clear()
            for rows, held in zip(got, files.values(), strict=True):
                _KEPT.update({n: str(rows.get(n) or "") for n in held})
        return {n: _KEPT.get(n, "") for n in names}
