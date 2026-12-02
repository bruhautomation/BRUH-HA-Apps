#!/usr/bin/env python3
"""A top-down picture of part of a Minecraft world, read from its files.

No plugin, no server command and no package: the world's own region files
(Anvil, `r.X.Z.mca`) are read here, the top block of every column inside
a box is looked up, and the result is painted one colour per block into a
PNG written by hand (zlib and struct are the whole encoder). It is what a
finished build in the companion's build log is shown as (`mcworld.BuildLog`), and
what `level.dat` is read with when the server cannot be asked the weather.

What it can read: Java Edition worlds from 1.16 on (the block-state
packing that never spans two longs), both the 1.18+ chunk layout
(`sections` / `block_states`) and the 1.16–1.17 one (`Level` / `Sections`
/ `Palette` / `BlockStates`), zlib, gzip, LZ4 and uncompressed chunks, and
a chunk stored beside its region in a `.mcc` file. LZ4 (the opt-in
`region-file-compression=lz4` since 1.20.5) is lz4-java's block stream,
decoded here by hand (`lz4_stream_decode`), because the standard library
has no LZ4.

Where a dimension's region files are moved in 26.1: every dimension,
vanilla or a data pack's, under `<world>/dimensions/<namespace>/<path>/`
(Paper too). `region_dir` knows that layout and the older ones and takes
the one that exists. A box that cannot be read says which of three causes
it was (`Unread`): no region folder for that dimension, a chunk never
generated, or a chunk stored in a way that cannot be read.

A world on disk is the world as of the last save. The panel asks the
server for a `save-all` before it draws a build that has just finished.
"""
from __future__ import annotations

import gzip
import math
import os
import re
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

# ---------------------------------------------------------------------------
# NBT
# ---------------------------------------------------------------------------
TAG_END, TAG_BYTE, TAG_SHORT, TAG_INT, TAG_LONG, TAG_FLOAT, TAG_DOUBLE = range(7)
TAG_BYTE_ARRAY, TAG_STRING, TAG_LIST, TAG_COMPOUND, TAG_INT_ARRAY, TAG_LONG_ARRAY = range(7, 13)


class NbtError(ValueError):
    """The bytes are not the NBT they were said to be."""


def _payload(buf: bytes, pos: int, tag: int) -> tuple[Any, int]:
    if tag == TAG_BYTE:
        return struct.unpack_from(">b", buf, pos)[0], pos + 1
    if tag == TAG_SHORT:
        return struct.unpack_from(">h", buf, pos)[0], pos + 2
    if tag == TAG_INT:
        return struct.unpack_from(">i", buf, pos)[0], pos + 4
    if tag == TAG_LONG:
        return struct.unpack_from(">q", buf, pos)[0], pos + 8
    if tag == TAG_FLOAT:
        return struct.unpack_from(">f", buf, pos)[0], pos + 4
    if tag == TAG_DOUBLE:
        return struct.unpack_from(">d", buf, pos)[0], pos + 8
    if tag == TAG_BYTE_ARRAY:
        n = struct.unpack_from(">i", buf, pos)[0]
        pos += 4
        return bytes(buf[pos:pos + n]), pos + n
    if tag == TAG_STRING:
        n = struct.unpack_from(">H", buf, pos)[0]
        pos += 2
        return bytes(buf[pos:pos + n]).decode("utf-8", "replace"), pos + n
    if tag == TAG_LIST:
        inner = buf[pos]
        n = struct.unpack_from(">i", buf, pos + 1)[0]
        pos += 5
        out = []
        for _ in range(max(0, n)):
            value, pos = _payload(buf, pos, inner)
            out.append(value)
        return out, pos
    if tag == TAG_COMPOUND:
        out: dict[str, Any] = {}
        while True:
            inner = buf[pos]
            pos += 1
            if inner == TAG_END:
                return out, pos
            n = struct.unpack_from(">H", buf, pos)[0]
            name = bytes(buf[pos + 2:pos + 2 + n]).decode("utf-8", "replace")
            out[name], pos = _payload(buf, pos + 2 + n, inner)
    if tag == TAG_INT_ARRAY:
        n = struct.unpack_from(">i", buf, pos)[0]
        return struct.unpack_from(f">{n}i", buf, pos + 4), pos + 4 + 4 * n
    if tag == TAG_LONG_ARRAY:
        # Unsigned, because these are bit fields: a block index is read
        # with shifts and a mask, and a negative long would sign-extend.
        n = struct.unpack_from(">i", buf, pos)[0]
        return struct.unpack_from(f">{n}Q", buf, pos + 4), pos + 4 + 8 * n
    raise NbtError(f"unknown NBT tag {tag}")


def read_nbt(data: bytes) -> dict[str, Any]:
    """The root compound of an uncompressed NBT document."""
    try:
        if not data or data[0] != TAG_COMPOUND:
            raise NbtError("an NBT document starts with a compound")
        n = struct.unpack_from(">H", data, 1)[0]
        value, _ = _payload(data, 3 + n, TAG_COMPOUND)
    except (struct.error, IndexError) as exc:
        raise NbtError(f"truncated NBT: {exc}") from exc
    return value


def read_nbt_file(path: Path) -> dict[str, Any]:
    """A gzipped (level.dat) or plain NBT file's root compound."""
    raw = Path(path).read_bytes()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return read_nbt(raw)


# ---------------------------------------------------------------------------
# Region files
# ---------------------------------------------------------------------------
SECTOR = 4096


# ---------------------------------------------------------------------------
# LZ4: lz4-java's block stream ("LZ4Block"), region compression type 4
# ---------------------------------------------------------------------------
# Minecraft writes an LZ4 chunk with lz4-java's LZ4BlockOutputStream: a
# series of blocks, each `LZ4Block` + a token (high nibble the method, 0x10
# stored or 0x20 LZ4; low nibble the size, a block holding at most
# 1 << (10 + n) bytes) + the compressed and original lengths and an xxHash32
# of the original (seed 0x9747b28c, top four bits cleared), all little-
# endian; an empty block ends it.
LZ4_MAGIC = b"LZ4Block"
LZ4_SEED = 0x9747B28C
_LZ4_RAW, _LZ4_LZ4 = 0x10, 0x20
_M32 = 0xFFFFFFFF
_P1, _P2, _P3, _P4, _P5 = 2654435761, 2246822519, 3266489917, 668265263, 374761393


class Lz4Error(ValueError):
    """The bytes are not the LZ4 they were said to be."""


def _rotl(v: int, r: int) -> int:
    return ((v << r) | (v >> (32 - r))) & _M32


def xxh32(data: bytes, seed: int = 0) -> int:
    """xxHash32, the checksum on every LZ4Block."""
    n = len(data)
    i = 0
    if n >= 16:
        v1, v2 = (seed + _P1 + _P2) & _M32, (seed + _P2) & _M32
        v3, v4 = seed & _M32, (seed - _P1) & _M32
        end = n - n % 16
        for a, b, c, d in struct.iter_unpack("<4I", data[:end]):
            v1 = (_rotl((v1 + a * _P2) & _M32, 13) * _P1) & _M32
            v2 = (_rotl((v2 + b * _P2) & _M32, 13) * _P1) & _M32
            v3 = (_rotl((v3 + c * _P2) & _M32, 13) * _P1) & _M32
            v4 = (_rotl((v4 + d * _P2) & _M32, 13) * _P1) & _M32
        h = (_rotl(v1, 1) + _rotl(v2, 7) + _rotl(v3, 12) + _rotl(v4, 18)) & _M32
        i = end
    else:
        h = (seed + _P5) & _M32
    h = (h + n) & _M32
    while i + 4 <= n:
        h = (_rotl((h + struct.unpack_from("<I", data, i)[0] * _P3) & _M32, 17) * _P4) & _M32
        i += 4
    while i < n:
        h = (_rotl((h + data[i] * _P5) & _M32, 11) * _P1) & _M32
        i += 1
    h ^= h >> 15
    h = (h * _P2) & _M32
    h ^= h >> 13
    h = (h * _P3) & _M32
    h ^= h >> 16
    return h


def lz4_block_decode(src: bytes, limit: int = 1 << 26) -> bytes:
    """One raw LZ4 block: sequences of literals and back-references."""
    out = bytearray()
    i, n = 0, len(src)
    try:
        while i < n:
            token = src[i]
            i += 1
            lit = token >> 4
            if lit == 15:
                while True:
                    b = src[i]
                    i += 1
                    lit += b
                    if b != 255:
                        break
            if i + lit > n:
                raise Lz4Error("literals run past the block")
            out += src[i:i + lit]
            i += lit
            if i >= n:
                break
            offset = src[i] | (src[i + 1] << 8)
            i += 2
            ml = token & 15
            if ml == 15:
                while True:
                    b = src[i]
                    i += 1
                    ml += b
                    if b != 255:
                        break
            ml += 4
            start = len(out) - offset
            if offset == 0 or start < 0:
                raise Lz4Error("a match reaches before the start")
            if offset >= ml:
                out += out[start:start + ml]
            else:
                pattern = bytes(out[start:])
                out += (pattern * (ml // offset + 1))[:ml]
            if len(out) > limit:
                raise Lz4Error("more data than a chunk holds")
    except IndexError:
        raise Lz4Error("the block ends mid-sequence") from None
    return bytes(out)


def lz4_stream_decode(data: bytes) -> bytes:
    """An LZ4Block stream, each block's checksum checked."""
    out = bytearray()
    pos, n = 0, len(data)
    while pos < n:
        if data[pos:pos + 8] != LZ4_MAGIC or pos + 21 > n:
            raise Lz4Error("not an LZ4Block stream")
        token = data[pos + 8]
        packed, size, check = struct.unpack_from("<iii", data, pos + 9)
        pos += 21
        method, level = token & 0xF0, token & 0x0F
        if size == 0:
            break
        if size < 0 or packed < 0 or size > 1 << (10 + level) or pos + packed > n:
            raise Lz4Error("a block's lengths do not fit")
        body = data[pos:pos + packed]
        pos += packed
        if method == _LZ4_RAW:
            if packed != size:
                raise Lz4Error("a stored block's lengths differ")
            block = body
        elif method == _LZ4_LZ4:
            block = lz4_block_decode(body, size)
            if len(block) != size:
                raise Lz4Error("a block decoded to the wrong length")
        else:
            raise Lz4Error(f"unknown LZ4Block method {method:#x}")
        if xxh32(block, LZ4_SEED) & 0x0FFFFFFF != check & 0x0FFFFFFF:
            raise Lz4Error("a block's checksum does not match")
        out += block
    return bytes(out)


# Region compression types: 1 gzip, 2 zlib, 3 none, 4 LZ4.
_DECOMPRESS = {1: gzip.decompress, 2: zlib.decompress, 3: bytes, 4: lz4_stream_decode}


def load_chunk(region_dir: Path, cx: int, cz: int) -> tuple[dict[str, Any] | None, str]:
    """Chunk (cx, cz)'s NBT and why not: `(root, "ok")`, or `(None, code)`
    with `no_region` (no such folder), `not_generated` (no file, or no
    chunk in it) or `unreadable:<what>` (a compression this cannot read, or
    damaged data)."""
    region = Path(region_dir)
    path = region / f"r.{cx >> 5}.{cz >> 5}.mca"
    try:
        with open(path, "rb") as f:
            header = f.read(SECTOR)
            i = 4 * ((cx & 31) + (cz & 31) * 32)
            if len(header) < i + 4:
                return None, "not_generated"
            offset = int.from_bytes(header[i:i + 3], "big")
            if offset == 0:
                return None, "not_generated"
            f.seek(offset * SECTOR)
            head = f.read(5)
            if len(head) < 5:
                return None, "unreadable:damaged"
            length = int.from_bytes(head[:4], "big")
            kind = head[4]
            data = f.read(max(0, length - 1))
    except FileNotFoundError:
        return None, "not_generated" if region.is_dir() else "no_region"
    except OSError:
        return None, "unreadable:damaged"
    try:
        if kind & 0x80:
            # Too big for the region: the chunk is its own file beside it.
            data = (region / f"c.{cx}.{cz}.mcc").read_bytes()
            kind &= 0x7F
        decompress = _DECOMPRESS.get(kind)
        if decompress is None:
            return None, f"unreadable:compression {kind}"
        return read_nbt(decompress(data)), "ok"
    except (OSError, zlib.error, EOFError, NbtError, Lz4Error, gzip.BadGzipFile):
        return None, "unreadable:damaged"


def read_chunk(region_dir: Path, cx: int, cz: int) -> dict[str, Any] | None:
    """Chunk (cx, cz)'s NBT from its region file, or None if not there."""
    return load_chunk(region_dir, cx, cz)[0]


def chunk_timestamps(region_file: Path) -> dict[tuple[int, int], int]:
    """{(cx, cz): when the server last wrote it} for every chunk a region
    file holds (its header's second table)."""
    m = re.match(r"^r\.(-?\d+)\.(-?\d+)\.mca$", Path(region_file).name)
    if not m:
        return {}
    rx, rz = int(m.group(1)), int(m.group(2))
    try:
        with open(region_file, "rb") as f:
            header = f.read(2 * SECTOR)
    except OSError:
        return {}
    if len(header) < 2 * SECTOR:
        return {}
    out = {}
    for i in range(1024):
        if int.from_bytes(header[4 * i:4 * i + 3], "big"):
            out[(rx * 32 + i % 32, rz * 32 + i // 32)] = int.from_bytes(
                header[SECTOR + 4 * i:SECTOR + 4 * i + 4], "big")
    return out


AIR = frozenset({"air", "cave_air", "void_air", "light", "structure_void", "barrier"})


class Chunk:
    """One chunk's blocks, looked up one at a time.

    Decoding a whole section is 4096 Python operations; a top-down picture
    needs a handful per column, so each lookup unpacks only its own index.
    """

    def __init__(self, root: dict[str, Any]):
        level = root.get("Level") if isinstance(root.get("Level"), dict) else root
        self.sections: dict[int, tuple[list[str], tuple, int]] = {}
        # The full block state of each palette entry ("minecraft:oak_door[
        # facing=north,half=lower,…]"), for `state`: what a box read and an
        # undo snapshot need, where a picture needs only the name.
        self.states: dict[int, list[str]] = {}
        for sec in level.get("sections") or level.get("Sections") or []:
            if not isinstance(sec, dict) or "Y" not in sec:
                continue
            states = sec.get("block_states")
            if isinstance(states, dict):
                palette, data = states.get("palette") or [], states.get("data") or ()
            else:
                palette, data = sec.get("Palette") or [], sec.get("BlockStates") or ()
            names = [_short(p.get("Name", "")) if isinstance(p, dict) else "air" for p in palette]
            if not names or all(n in AIR for n in names):
                continue
            bits = max(4, (len(names) - 1).bit_length())
            self.sections[int(sec["Y"])] = (names, tuple(data), bits)
            self.states[int(sec["Y"])] = [_state(p) for p in palette]
        self.top_section = max(self.sections) if self.sections else None
        self.bottom_section = min(self.sections) if self.sections else None

    def block(self, lx: int, y: int, lz: int) -> str:
        sec = self.sections.get(y >> 4)
        if sec is None:
            return "air"
        names, data, bits = sec
        if len(names) == 1 or not data:
            return names[0]
        idx = ((y & 15) * 16 + lz) * 16 + lx
        per = 64 // bits
        word = idx // per
        if word >= len(data):
            return "air"
        v = (data[word] >> ((idx % per) * bits)) & ((1 << bits) - 1)
        return names[v] if v < len(names) else "air"

    def _index(self, lx: int, y: int, lz: int) -> int | None:
        sec = self.sections.get(y >> 4)
        if sec is None:
            return None
        names, data, bits = sec
        if len(names) == 1 or not data:
            return 0
        idx = ((y & 15) * 16 + lz) * 16 + lx
        per = 64 // bits
        word = idx // per
        if word >= len(data):
            return None
        v = (data[word] >> ((idx % per) * bits)) & ((1 << bits) - 1)
        return v if v < len(names) else None

    def state(self, lx: int, y: int, lz: int) -> str:
        """The block's full state, e.g. `minecraft:red_bed[facing=east,
        occupied=false,part=head]`; `minecraft:air` where nothing is."""
        v = self._index(lx, y, lz)
        if v is None:
            return "minecraft:air"
        return self.states[y >> 4][v]

    def top(self, lx: int, lz: int, y_top: int, y_bottom: int) -> tuple[str, int] | None:
        """The highest non-air block in the column between the two heights."""
        if self.top_section is None:
            return None
        y = min(y_top, self.top_section * 16 + 15)
        floor = max(y_bottom, self.bottom_section * 16)
        while y >= floor:
            if (y >> 4) not in self.sections:
                y = (y >> 4) * 16 - 1
                continue
            name = self.block(lx, y, lz)
            if name not in AIR:
                return name, y
            y -= 1
        return None


def has_sections(root: dict[str, Any]) -> bool:
    """Whether a chunk's NBT carries block sections where every known layout
    puts them (`sections` since 1.18, `Level.Sections` before). An all-air
    chunk still has the list; a chunk without it is a layout not known."""
    level = root.get("Level") if isinstance(root.get("Level"), dict) else root
    return isinstance(level.get("sections"), list) or isinstance(level.get("Sections"), list)


def _short(name: str) -> str:
    return name.split(":", 1)[1] if ":" in name else name


def _state(entry: Any) -> str:
    """A palette entry as the block state a command takes."""
    if not isinstance(entry, dict):
        return "minecraft:air"
    name = str(entry.get("Name") or "minecraft:air")
    if ":" not in name:
        name = "minecraft:" + name
    props = entry.get("Properties")
    if isinstance(props, dict) and props:
        name += "[" + ",".join(f"{k}={props[k]}" for k in sorted(props)) + "]"
    return name


# A box read (`box_states`) is held to this many cells: the companion reads a
# room or a small build, never a landscape.
BOX_MAX = 32 * 32 * 32


@dataclass(frozen=True)
class Unread:
    """Why a box could not be read: `code` is `no_region`, `not_generated`
    or `unreadable`; `why` says it in a sentence; `chunk` is the first chunk
    that could not be read."""
    code: str
    why: str
    chunk: tuple[int, int] | None = None


def unread(region: Path, chunk: tuple[int, int], status: str) -> Unread:
    cx, cz = chunk
    where = f"chunk {cx}, {cz} — x {cx * 16} to {cx * 16 + 15}, z {cz * 16} to {cz * 16 + 15}"
    if status == "no_region":
        return Unread("no_region", "The world has no saved region files for that dimension "
                      f"(nothing in {'/'.join(Path(region).parts[-4:])}) — nobody has been there yet, or the world is stored somewhere else.",
                      chunk)
    if status == "not_generated":
        return Unread("not_generated", f"Part of that area ({where}) has never been generated "
                      "or saved yet; somebody has to go there first.", chunk)
    what = status.split(":", 1)[-1]
    if what == "damaged":
        return Unread("unreadable", f"The saved data of {where} is damaged or cut short, so it "
                      "cannot be read.", chunk)
    if what.startswith("layout"):
        return Unread("unreadable", f"Part of that area ({where}) is saved in a chunk {what}, "
                      "so its blocks cannot be read from disk.", chunk)
    return Unread("unreadable", f"Part of that area ({where}) is stored with a {what} this "
                  "panel cannot read.", chunk)


# A box read (`box_states`) is held to this many cells: the companion reads a
# room or a small build, never a landscape.
BOX_MAX = 32 * 32 * 32


def box_states(region: Path, x1: int, y1: int, z1: int, x2: int, y2: int,
               z2: int, limit: int | None = BOX_MAX) -> dict[tuple[int, int, int], str] | Unread:
    """Every cell's block state in the box (inclusive corners), air
    included — or `Unread` saying why not when any chunk the box touches
    cannot be read: a partial answer would be a wrong one."""
    x1, x2 = sorted((int(x1), int(x2)))
    y1, y2 = sorted((int(y1), int(y2)))
    z1, z2 = sorted((int(z1), int(z2)))
    if limit is not None and (x2 - x1 + 1) * (y2 - y1 + 1) * (z2 - z1 + 1) > limit:
        raise ValueError(f"at most {limit} blocks in one read")
    chunks: dict[tuple[int, int], Chunk] = {}
    out: dict[tuple[int, int, int], str] = {}
    for x in range(x1, x2 + 1):
        for z in range(z1, z2 + 1):
            key = (x >> 4, z >> 4)
            chunk = chunks.get(key)
            if chunk is None:
                root, status = load_chunk(region, *key)
                if root is None:
                    return unread(region, key, status)
                if not has_sections(root):
                    # A chunk with no block sections where every known
                    # layout keeps them is a format this reader does not
                    # know: all air would be a confident wrong answer (#620).
                    return unread(region, key, "unreadable:layout this panel does not know "
                                  f"(it holds {', '.join(sorted(map(str, root))[:12])})")
                chunk = chunks[key] = Chunk(root)
            for y in range(y1, y2 + 1):
                out[(x, y, z)] = chunk.state(x & 15, y, z & 15)
    return out


def _dimension_parts(dimension: str) -> tuple[str, str]:
    """(namespace, path) of a dimension id; bare vanilla names allowed."""
    dim = str(dimension or "overworld").strip().lower()
    ns, _, path = dim.rpartition(":")
    ns = ns or "minecraft"
    path = {"nether": "the_nether", "end": "the_end", "": "overworld"}.get(path, path) \
        if ns == "minecraft" else path
    return ns, path


def region_dirs(world_dir: Path, dimension: str) -> list[Path]:
    """Every place a dimension's region files may be, newest layout first.

    26.1 and later (vanilla and Paper): `<world>/dimensions/<ns>/<path>/region`.
    Before: the overworld in `<world>/region`; vanilla keeps the Nether and
    the End inside the world folder (DIM-1, DIM1); Paper/Spigot give each
    its own world folder beside it (`world_nether/DIM-1`, `world_the_end/DIM1`).
    """
    world_dir = Path(world_dir)
    ns, path = _dimension_parts(dimension)
    out = [world_dir / "dimensions" / ns / path / "region"]
    if ns != "minecraft":
        return out
    side = {"the_nether": ("_nether", "DIM-1"), "the_end": ("_the_end", "DIM1")}.get(path)
    if side is None:
        out.append(world_dir / "region")
    else:
        suffix, legacy = side
        beside = world_dir.parent / f"{world_dir.name}{suffix}"
        out += [beside / "dimensions" / ns / path / "region",
                beside / legacy / "region", world_dir / legacy / "region"]
    return out


def region_dir(world_dir: Path, dimension: str) -> Path:
    """Where a dimension's region files are: the first layout that exists;
    with none, where this world's layout would put them (26.1's when the
    world has a `dimensions` folder)."""
    cands = region_dirs(world_dir, dimension)
    for cand in cands:
        if cand.is_dir():
            return cand
    if (Path(world_dir) / "dimensions").is_dir() or len(cands) == 1:
        return cands[0]
    return cands[-1] if len(cands) > 2 else cands[1]


# ---------------------------------------------------------------------------
# Colours
# ---------------------------------------------------------------------------
DYES = {
    "white": (233, 236, 236), "orange": (240, 118, 19), "magenta": (189, 68, 179),
    "light_blue": (58, 175, 217), "yellow": (248, 197, 39), "lime": (112, 185, 25),
    "pink": (237, 141, 172), "gray": (62, 68, 71), "light_gray": (142, 142, 134),
    "cyan": (21, 137, 145), "purple": (121, 42, 172), "blue": (53, 57, 157),
    "brown": (114, 71, 40), "green": (84, 109, 27), "red": (160, 39, 34),
    "black": (20, 21, 25),
}
# The first keyword a block's name contains decides its colour; the order
# matters (`grass_block` before `grass`, `redstone` before `stone`).
KEYWORDS: tuple[tuple[str, tuple[int, int, int]], ...] = (
    ("water", (52, 92, 196)), ("lava", (226, 96, 20)), ("ice", (150, 190, 240)),
    ("snow", (240, 246, 250)), ("grass_block", (98, 152, 58)), ("moss", (89, 110, 45)),
    ("leaves", (60, 120, 40)), ("short_grass", (98, 152, 58)), ("tall_grass", (98, 152, 58)),
    ("fern", (88, 140, 52)), ("vine", (70, 120, 40)), ("lily_pad", (40, 120, 40)),
    ("sandstone", (216, 203, 155)), ("red_sand", (190, 102, 33)), ("sand", (219, 207, 163)),
    ("gravel", (136, 126, 126)), ("clay", (160, 166, 179)), ("mud", (60, 57, 60)),
    ("dirt", (134, 96, 67)), ("farmland", (110, 75, 50)), ("path", (148, 122, 65)),
    ("podzol", (91, 63, 24)), ("mycelium", (111, 99, 105)),
    ("deepslate", (80, 80, 82)), ("blackstone", (42, 36, 41)), ("redstone", (170, 20, 10)),
    ("netherrack", (110, 50, 50)), ("nether_brick", (44, 22, 26)), ("soul", (81, 62, 50)),
    ("basalt", (80, 80, 86)), ("end_stone", (219, 222, 158)), ("purpur", (169, 125, 169)),
    ("obsidian", (20, 18, 30)), ("bedrock", (60, 60, 60)), ("prismarine", (99, 156, 151)),
    ("quartz", (235, 229, 222)), ("copper", (192, 107, 79)), ("gold", (246, 208, 61)),
    ("iron", (220, 220, 220)), ("diamond", (98, 237, 228)), ("emerald", (42, 203, 88)),
    ("lapis", (31, 67, 140)), ("amethyst", (133, 97, 191)), ("glowstone", (250, 213, 140)),
    ("lantern", (250, 200, 110)), ("torch", (250, 200, 110)), ("glass", (200, 230, 240)),
    ("stone_brick", (122, 121, 122)), ("tuff_brick", (98, 104, 96)), ("brick", (150, 97, 83)), ("terracotta", (152, 94, 67)), ("mangrove", (117, 54, 48)),
    ("cherry", (226, 178, 172)), ("bamboo", (193, 173, 80)), ("crimson", (101, 48, 70)),
    ("warped", (43, 104, 99)), ("dark_oak", (66, 43, 20)), ("spruce", (115, 85, 49)),
    ("birch", (192, 175, 121)), ("jungle", (160, 115, 80)), ("acacia", (168, 90, 50)),
    ("oak", (162, 130, 78)), ("log", (109, 85, 50)), ("wood", (109, 85, 50)),
    ("planks", (162, 130, 78)), ("bookshelf", (117, 94, 59)), ("hay", (166, 136, 38)),
    ("pumpkin", (198, 118, 24)), ("melon", (111, 145, 30)), ("cactus", (85, 127, 43)),
    ("flower", (200, 80, 120)), ("poppy", (200, 40, 40)), ("dandelion", (240, 220, 40)),
    ("tulip", (220, 100, 60)), ("rail", (120, 110, 100)), ("chest", (163, 116, 46)),
    ("andesite", (136, 136, 136)), ("diorite", (188, 188, 188)), ("granite", (149, 103, 85)),
    ("tuff", (108, 109, 102)), ("calcite", (223, 224, 220)), ("cobblestone", (122, 122, 122)),
    ("stone", (125, 125, 125)), ("ore", (130, 130, 130)),
)
UNKNOWN = (128, 128, 128)
EMPTY = (0, 0, 0, 0)


def colour(name: str) -> tuple[int, int, int]:
    """A block's colour on the map: its dye if it has one, else a keyword's."""
    name = _short(name)
    for dye in sorted(DYES, key=len, reverse=True):
        if name.startswith(dye + "_"):
            return DYES[dye]
    for word, rgb in KEYWORDS:
        if word in name:
            return rgb
    return UNKNOWN


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
MAX_SIDE = 256          # blocks; a bigger box is drawn around its middle
TARGET_PX = 512         # the picture's longer side, roughly


def _clip(lo: int, hi: int) -> tuple[int, int]:
    lo, hi = min(lo, hi), max(lo, hi)
    if hi - lo + 1 > MAX_SIDE:
        mid = (lo + hi) // 2
        lo, hi = mid - MAX_SIDE // 2, mid - MAX_SIDE // 2 + MAX_SIDE - 1
    return lo, hi


LIVE_CELLS = 262_144     # BRUH Sight's cap on one read; a box is read in tiles under it
WORLD_FLOOR = -2048      # below every world's floor: "all the way down"


def _live_tops(live: Callable[[tuple], dict | None], x1: int, z1: int, x2: int, z2: int,
               y_top: int, y_bottom: int) -> dict[tuple[int, int], tuple[str, int] | None]:
    """The columns BRUH Sight could read, tile by tile: {(x, z): top or None}.
    A tile it could not read is left out, and read from the disk."""
    span = y_top - y_bottom + 1
    side = max(1, min(64, math.isqrt(LIVE_CELLS // max(1, span))))
    out: dict[tuple[int, int], tuple[str, int] | None] = {}
    for tz in range(z1, z2 + 1, side):
        for tx in range(x1, x2 + 1, side):
            got = live((tx, y_bottom, tz, min(x2, tx + side - 1), y_top, min(z2, tz + side - 1)))
            if got:
                out.update(got)
    return out


def top_blocks(region: Path, x1: int, z1: int, x2: int, z2: int,
               y_top: int = 319, y_bottom: int = -64, *,
               live: Callable[[tuple], dict | None] | None = None,
               ground: bool = False) -> list[list[tuple[str, int] | None]]:
    """The top block of every column in the box, as rows (north to south).

    `live` reads a box from the running server (BRUH Sight's `tops`): the
    world as it is now, where the region files are the last save (1581).
    With `ground`, a column with nothing between the heights shows what is
    below them — the land the build stands on — at its own height."""
    x1, x2 = _clip(x1, x2)
    z1, z2 = _clip(z1, z2)
    known = _live_tops(live, x1, z1, x2, z2, y_top, y_bottom) if live else {}
    chunks: dict[tuple[int, int], Chunk | None] = {}
    rows = []
    for z in range(z1, z2 + 1):
        row = []
        for x in range(x1, x2 + 1):
            cell = known.get((x, z))
            if cell is None:
                key = (x >> 4, z >> 4)
                if key not in chunks:
                    root = read_chunk(region, *key)
                    chunks[key] = Chunk(root) if root else None
                chunk = chunks[key]
                if chunk and (x, z) not in known:
                    cell = chunk.top(x & 15, z & 15, y_top, y_bottom)
                if chunk and cell is None and ground:
                    cell = chunk.top(x & 15, z & 15, y_bottom - 1, WORLD_FLOOR)
            row.append(cell)
        rows.append(row)
    return rows


def paint(rows: list[list[tuple[str, int] | None]],
          floor: int | None = None) -> tuple[int, int, list[bytes]]:
    """RGBA pixel rows for a grid of top blocks, shaded like an in-game map.

    A block higher than the one north of it is lighter and a lower one
    darker, which is how a Minecraft map shows height without contour lines.
    With `floor` (a build's lowest height), the build's blocks are lit by
    how high they stand and the land below the floor is drawn dimmed, so a
    build of the same grey stone as its ground still stands out (1581).
    """
    h = len(rows)
    w = len(rows[0]) if h else 0
    scale = max(1, min(8, TARGET_PX // max(1, w, h)))
    heights = [c[1] for row in rows for c in row
               if c is not None and (floor is None or c[1] >= floor)]
    lo, hi = (min(heights), max(heights)) if heights else (0, 0)
    out = []
    for zi, row in enumerate(rows):
        line = bytearray()
        for xi, cell in enumerate(row):
            if cell is None:
                px = EMPTY
            else:
                name, y = cell
                r, g, b = colour(name)
                north = rows[zi - 1][xi] if zi else None
                f = 1.0
                if north is not None and "water" not in name:
                    f = 1.12 if y > north[1] else 0.86 if y < north[1] else 1.0
                if floor is not None:
                    f *= 0.62 if y < floor else 0.85 + 0.3 * ((y - lo) / (hi - lo) if hi > lo else 1)
                if f != 1.0:
                    r, g, b = (max(0, min(255, int(c * f))) for c in (r, g, b))
                px = (r, g, b, 255)
            line.extend(bytes(px) * scale)
        out.extend([bytes(line)] * scale)
    return w * scale, h * scale, out


def write_png(path: Path, width: int, height: int, rows: list[bytes]) -> None:
    """An RGBA PNG, written to a temporary file and moved into place."""
    def chunk(kind: bytes, body: bytes) -> bytes:
        return (struct.pack(">I", len(body)) + kind + body
                + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + r for r in rows)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(png)
    os.replace(tmp, path)


def render_bounds(world_dir: Path, bounds: dict[str, Any], out: Path, *,
                  live: Callable[[str, tuple], dict | None] | None = None) -> dict[str, Any]:
    """Draw a build's box from above into `out`.

    `bounds` is the build log's: x1, z1, x2, z2, optional y1/y2 (the top
    block is looked for between them, and the land below them is drawn
    dimmed where nothing stands) and dimension. `live(dimension, box)` is
    BRUH Sight's `tops`, read first; the region files fill what it cannot.
    Answers what was drawn, or `{"error": ...}` in words when there was
    nothing to draw.
    """
    try:
        x1, z1, x2, z2 = (int(bounds[k]) for k in ("x1", "z1", "x2", "z2"))
    except (KeyError, TypeError, ValueError):
        return {"error": "A picture needs the build's corners (x1, z1, x2, z2)."}
    ys = [int(bounds[k]) for k in ("y1", "y2") if isinstance(bounds.get(k), (int, float))]
    y_top, y_bottom = (max(ys), min(ys)) if len(ys) == 2 else (319, -64)
    dimension = str(bounds.get("dimension") or "overworld")
    region = region_dir(world_dir, dimension)
    if not region.is_dir() and live is None:
        return {"error": f"The world has no region files at {region}."}
    reader = (lambda box: live(dimension, box)) if live else None
    rows = top_blocks(region, x1, z1, x2, z2, y_top, y_bottom, live=reader, ground=len(ys) == 2)
    filled = sum(1 for row in rows for c in row if c is not None and c[1] >= y_bottom)
    if not filled:
        return {"error": "Nothing is saved in that box yet (the chunks are not on disk)."}
    w, h, pixels = paint(rows, floor=y_bottom if len(ys) == 2 else None)
    write_png(out, w, h, pixels)
    return {"path": str(out), "width": w, "height": h, "columns": filled}


__all__ = ["read_nbt", "read_nbt_file", "read_chunk", "load_chunk", "Chunk", "region_dir",
           "region_dirs", "colour", "top_blocks", "paint", "write_png", "render_bounds",
           "NbtError", "box_states", "BOX_MAX", "Unread", "unread", "chunk_timestamps",
           "xxh32", "lz4_block_decode", "lz4_stream_decode", "Lz4Error", "LZ4_SEED"]
