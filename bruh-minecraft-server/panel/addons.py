#!/usr/bin/env python3
"""The add-on browser: server-side content from Modrinth, for every device.

What Realms calls an add-on is a Bedrock *behavior pack*, and a Java
server cannot run one. What it can do is better suited to a house full of
iPads: anything that runs on the SERVER reaches every player whatever they
play on, because Geyser translates the result and nothing is installed on
the device. So the browser offers four kinds, each with an honest answer to
"will the iPad get this":

* **plugin** (Paper / Purpur / Folia) — server code. Every Java and Bedrock
  player gets it, nothing to install. The Realms feel exactly.
* **datapack** — recipes, loot, world generation, advancements. Server
  side, so every player gets it; it lives in the world's own `datapacks/`.
* **mod** (Fabric / Forge) — only the ones Modrinth marks as needing
  nothing on the client, because a mod the client must also have is a mod
  an iPad can never join with.
* **resourcepack** — textures. Java clients are offered it on join through
  `server.properties`; Bedrock clients get a converted copy pushed by
  Geyser, and the conversion is best-effort (flat textures convert, custom
  models and sounds do not) — which the card says rather than promising.

Four rules, each a place this could quietly go wrong.

* **The server decides what is offered, not the search box.** A plugin on
  a Fabric server is a jar nothing loads; the kinds offered, the loaders
  asked for and the game version filtered on all come off the running
  server (`server_type` and `.server-meta.json`), so a result the browser
  shows is one this server can run.
* **A download is only what Modrinth said it was.** The URL has to be on
  Modrinth's CDN, the size is capped, and the file's SHA-512 has to match
  the hash the API published beside it — a mismatch is a refusal, not a
  warning, because the file is about to be executed by the JVM.
* **Required dependencies come with it**, and are recorded as such, so
  removing the thing you asked for does not leave a library you never
  chose, and removing a library something still needs is refused.
* **The record is per world** (`.bruh-addons.json` in the world folder),
  because plugins, datapacks and mods are per world here; switching worlds
  shows that world's own list.

Nothing here touches a running server; the panel says what needs a restart
and does the reload a datapack can take live.
"""
from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
import urllib.parse
from pathlib import Path
from typing import Any

MODRINTH_API = os.environ.get("MODRINTH_API", "https://api.modrinth.com/v2")
USER_AGENT = "bruhautomation/BRUH-HA-Apps (bruh-minecraft-server; https://github.com/bruhautomation/BRUH-HA-Apps)"
# Where a download may come from. Modrinth serves every file off its CDN;
# anything else in a `url` field is not something this browser vouches for.
DOWNLOAD_HOSTS = {"cdn.modrinth.com"}
MAX_DOWNLOAD = 150 * 1024 * 1024
MAX_DEPENDENCY_DEPTH = 3
MANIFEST_NAME = ".bruh-addons.json"
PAGE_SIZE = 20

PLUGIN_LOADERS = {
    "paper": ["paper", "spigot", "bukkit"],
    "purpur": ["purpur", "paper", "spigot", "bukkit"],
    "folia": ["folia"],
}
MOD_LOADERS = {"fabric": ["fabric"], "forge": ["forge"]}

KINDS = ("plugin", "datapack", "mod", "resourcepack")
KIND_LABELS = {
    "plugin": "Plugins",
    "datapack": "Data packs",
    "mod": "Server mods",
    "resourcepack": "Resource packs",
}
KIND_SINGULAR = {
    "plugin": "a plugin",
    "datapack": "a data pack",
    "mod": "a server mod",
    "resourcepack": "a resource pack",
}
# The one sentence each kind owes somebody deciding whether the iPad will
# see it. Shown on every card, so it is short.
REACH = {
    "plugin": "Runs on the server — every player gets it, iPad and console included.",
    "datapack": "Runs on the server — every player gets it, iPad and console included.",
    "mod": "Server-side only — every player gets it, nothing to install on a device.",
    "resourcepack": "Java players are offered it on join; Bedrock/iPad players get a "
                    "converted copy (flat textures only — custom models do not convert).",
}

SAFE_FILE = re.compile(r"^[A-Za-z0-9._+-]{1,128}\.(jar|zip)$")
# A plugin or mod turned off from the list keeps its file under this suffix:
# the server loads only `*.jar`, so the file stays in the world, unloaded,
# and turning it on again is the same rename back. A data pack is loaded
# from `datapacks/` whatever its name (a folder is a pack too), so one that
# is turned off moves, under the same suffix, into a folder beside it that
# the server never reads.
OFF_SUFFIX = ".disabled"
DATAPACKS_OFF = "datapacks-off"
PROJECT_ID = re.compile(r"^[A-Za-z0-9]{2,64}$")
VERSION_RE = re.compile(r"(\d+\.\d+(?:\.\d+)?)")


class AddonError(Exception):
    """A refusal with a sentence a person can act on."""


# ---------------------------------------------------------------------------
# What this server can run
# ---------------------------------------------------------------------------
def kinds_for(server_type: str) -> list[str]:
    """The kinds this server can load, in the order the browser shows them."""
    st = (server_type or "").lower()
    out = []
    if st in PLUGIN_LOADERS:
        out.append("plugin")
    if st in MOD_LOADERS:
        out.append("mod")
    out += ["datapack", "resourcepack"]
    return out


def loaders_for(kind: str, server_type: str) -> list[str]:
    st = (server_type or "").lower()
    if kind == "plugin":
        return PLUGIN_LOADERS.get(st, [])
    if kind == "mod":
        return MOD_LOADERS.get(st, [])
    if kind == "datapack":
        return ["datapack"]
    if kind == "resourcepack":
        return ["minecraft"]
    return []


def game_version(meta: dict | None, stats: dict | None) -> str:
    """The Minecraft version this server runs, or "" when nothing says.

    `.server-meta.json` is what the downloader resolved and is exact;
    the status ping's version name ("Paper 1.21.4") is the fallback. An
    empty answer turns the version filter off rather than guessing one,
    because a wrong version filter hides every correct result.
    """
    for raw in ((meta or {}).get("version"), (stats or {}).get("version")):
        m = VERSION_RE.search(str(raw or ""))
        if m:
            return m.group(1)
    return ""


def search_params(kind: str, query: str, server_type: str, version: str,
                  offset: int = 0) -> dict[str, str]:
    """The query string for Modrinth's /search, facets and all."""
    if kind not in kinds_for(server_type):
        raise AddonError(
            f"This server runs {server_type or 'an unknown server type'}, which "
            f"cannot load {KIND_LABELS.get(kind, kind).lower()}.")
    facets: list[list[str]] = [[f"project_type:{kind}"]]
    loaders = loaders_for(kind, server_type)
    if kind in ("plugin", "mod") and loaders:
        facets.append([f"categories:{loader}" for loader in loaders])
    if kind == "mod":
        # Only what a vanilla client (and so a Bedrock one through Geyser)
        # can join without: the client side may be optional, never required.
        facets.append(["client_side:optional", "client_side:unsupported"])
        facets.append(["server_side:required", "server_side:optional"])
    if version:
        facets.append([f"versions:{version}"])
    return {
        "query": (query or "").strip()[:100],
        "facets": json.dumps(facets),
        "index": "relevance" if (query or "").strip() else "downloads",
        "limit": str(PAGE_SIZE),
        "offset": str(max(0, int(offset or 0))),
    }


def published_as(project: dict, kind: str) -> bool:
    """Whether Modrinth publishes this project as `kind`.

    `/project` answers a single `project_type`, and it is the project's
    *first* type, not its only one: a plugin is `mod`, and so is anything
    that ships as a mod AND a data pack (VeinMiner is `mod` with a
    `datapack` loader beside `fabric` and `paper`). Search already filtered
    on the right type, so comparing that one field refused every plugin and
    every multi-format data pack the browser had just offered. What a
    project is published as is its `loaders`; the type field only decides
    for a project that lists none.
    """
    loaders = {str(x).lower() for x in project.get("loaders") or []}
    if kind == "plugin":
        wanted = {name for names in PLUGIN_LOADERS.values() for name in names}
    elif kind == "mod":
        wanted = {name for names in MOD_LOADERS.values() for name in names} | {"neoforge", "quilt"}
    elif kind == "datapack":
        wanted = {"datapack"}
    else:
        wanted = set()
    if loaders & wanted:
        return True
    return project.get("project_type") == kind


# A loader's name as a part of a version number ("2.0-paper", "bukkit-2.6"):
# the builds of one release differ in it, the release does not.
_LOADER_PART = re.compile(
    r"(?:^|(?<=[-+_. ]))(?:"
    + "|".join(sorted({n for names in (*PLUGIN_LOADERS.values(), *MOD_LOADERS.values())
                       for n in names}))
    + r")(?:[-+_. ]|$)")


def _release(version: dict) -> str:
    """The release a build belongs to, or "" when it has no number."""
    number = str(version.get("version_number") or "").lower()
    return _LOADER_PART.sub("", number).strip("-+_. ")


def _loader_rank(version: dict, loaders: list[str]) -> int:
    """How far down this server's list the build's best loader is."""
    has = set(version.get("loaders") or [])
    return next((i for i, name in enumerate(loaders) if name in has), len(loaders))


def _build_name(version: dict, loaders: list[str]) -> str:
    """Which server a build is for ("paper"): the one its number names, else
    the one of its loaders this server likes best."""
    named = _LOADER_PART.search(str(version.get("version_number") or "").lower())
    if named:
        return named.group(0).strip("-+_. ")
    return next((name for name in loaders if name in (version.get("loaders") or [])), "")


def pick_version(versions: list[dict], loaders: list[str], version: str) -> dict | None:
    """The newest release (else newest anything) this server can load, and of
    that release's builds the one made for this server: `loaders` is in order
    of preference, and a project may publish a Paper jar and a Spigot jar of
    one release seconds apart, in either order."""
    fits = []
    for v in versions or []:
        if not isinstance(v, dict):
            continue
        if loaders and not set(v.get("loaders") or []) & set(loaders):
            continue
        if version and version not in (v.get("game_versions") or []):
            continue
        if not any(isinstance(f, dict) and f.get("url") for f in v.get("files") or []):
            continue
        fits.append(v)
    if not fits:
        return None
    fits.sort(key=lambda v: str(v.get("date_published") or ""), reverse=True)
    fits = [v for v in fits if v.get("version_type") == "release"] or fits
    release = _release(fits[0])
    same = [v for v in fits if release and _release(v) == release] or fits[:1]
    return min(same, key=lambda v: _loader_rank(v, loaders))


def primary_file(version: dict) -> dict:
    files = [f for f in version.get("files") or [] if isinstance(f, dict) and f.get("url")]
    for f in files:
        if f.get("primary"):
            return f
    return files[0]


def safe_filename(name: str, slug: str, kind: str) -> str:
    """The file name to write, or one made from the slug when it is not safe."""
    ext = ".jar" if kind in ("plugin", "mod") else ".zip"
    name = os.path.basename(str(name or ""))
    if SAFE_FILE.match(name) and name.endswith(ext):
        return name
    stem = re.sub(r"[^A-Za-z0-9._+-]", "-", str(slug or "addon"))[:100].strip(".-") or "addon"
    return stem + ext


def download_allowed(url: str) -> bool:
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    return parts.scheme in ("https", "http") and parts.hostname in DOWNLOAD_HOSTS


def normalise_hit(hit: dict, kind: str, installed: dict) -> dict:
    pid = str(hit.get("project_id") or "")
    return {
        "id": pid,
        "slug": hit.get("slug") or "",
        "title": hit.get("title") or hit.get("slug") or pid,
        "description": (hit.get("description") or "")[:300],
        "author": hit.get("author") or "",
        "icon": hit.get("icon_url") or "",
        "downloads": int(hit.get("downloads") or 0),
        "kind": kind,
        "kind_label": KIND_SINGULAR[kind].split(" ", 1)[1].capitalize(),
        "reach": REACH[kind],
        "installed": pid in installed,
        "url": f"https://modrinth.com/{kind}/{hit.get('slug') or pid}",
    }


# ---------------------------------------------------------------------------
# The per-world record
# ---------------------------------------------------------------------------
def manifest_path(server_dir: Path) -> Path:
    return Path(server_dir) / MANIFEST_NAME


def read_manifest(server_dir: Path) -> dict[str, dict]:
    try:
        data = json.loads(manifest_path(server_dir).read_text())
    except (OSError, ValueError):
        return {}
    items = data.get("installed") if isinstance(data, dict) else None
    return {k: v for k, v in (items or {}).items() if isinstance(v, dict)}


def write_manifest(server_dir: Path, items: dict[str, dict]) -> None:
    path = manifest_path(server_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".bruh-addons.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump({"installed": items}, fh, indent=2, sort_keys=True)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def destination(kind: str, server_dir: Path, level_name: str, packs_dir: Path) -> Path:
    server_dir = Path(server_dir)
    if kind == "plugin":
        return server_dir / "plugins"
    if kind == "mod":
        return server_dir / "mods"
    if kind == "datapack":
        level = level_name if re.fullmatch(r"[A-Za-z0-9._ -]{1,64}", level_name or "") \
            and ".." not in level_name else "world"
        return server_dir / level / "datapacks"
    return Path(packs_dir)


def off_folder(kind: str, server_dir: Path, level_name: str, packs_dir: Path) -> Path:
    """Where a turned-off entry of this kind is kept: beside the others for
    a plugin or mod (the suffix is enough), outside `datapacks/` for a pack."""
    dest = destination(kind, server_dir, level_name, packs_dir)
    return dest.parent / DATAPACKS_OFF if kind == "datapack" else dest


def entry_folder(ctx: "Context", kind: str, name: str) -> Path:
    """The folder a listed entry (`file` as the list gives it) is in."""
    if kind == "datapack" and name.endswith(OFF_SUFFIX):
        return off_folder(kind, ctx.server_dir, ctx.level_name, ctx.packs_dir)
    return destination(kind, ctx.server_dir, ctx.level_name, ctx.packs_dir)


def needed_by(items: dict[str, dict], project_id: str) -> list[str]:
    """Titles of installed add-ons that list this one as a requirement."""
    return [v.get("title") or k for k, v in items.items()
            if project_id in (v.get("requires") or []) and k != project_id]


# ---------------------------------------------------------------------------
# Talking to Modrinth
# ---------------------------------------------------------------------------
class Modrinth:
    """The three calls the browser makes, over one aiohttp session."""

    def __init__(self, session, base: str | None = None):
        self.session = session
        self.base = (base or MODRINTH_API).rstrip("/")

    async def _get(self, path: str, params: dict | None = None) -> Any:
        async with self.session.get(f"{self.base}{path}", params=params,
                                    headers={"User-Agent": USER_AGENT}) as resp:
            if resp.status == 404:
                raise AddonError("Modrinth has no such project.")
            if resp.status == 429:
                raise AddonError("Modrinth is rate-limiting this server; try again in a minute.")
            if resp.status != 200:
                raise AddonError(f"Modrinth answered HTTP {resp.status}.")
            return await resp.json(content_type=None)

    async def search(self, params: dict) -> dict:
        return await self._get("/search", params)

    async def project(self, project_id: str) -> dict:
        return await self._get(f"/project/{urllib.parse.quote(project_id, safe='')}")

    async def versions(self, project_id: str, loaders: list[str], version: str) -> list:
        params = {}
        if loaders:
            params["loaders"] = json.dumps(loaders)
        if version:
            params["game_versions"] = json.dumps([version])
        return await self._get(
            f"/project/{urllib.parse.quote(project_id, safe='')}/version", params)

    async def download(self, url: str, dest: Path, sha512: str) -> None:
        """Stream a file to `dest`, refusing anything Modrinth did not publish."""
        if not download_allowed(url):
            raise AddonError("That download is not on Modrinth's CDN, so it was not fetched.")
        if not re.fullmatch(r"[0-9a-f]{128}", sha512 or ""):
            raise AddonError("Modrinth published no SHA-512 for that file, so it cannot be checked.")
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(dest.parent), prefix=".download.", suffix=".part")
        digest = hashlib.sha512()
        total = 0
        try:
            with os.fdopen(fd, "wb") as fh:
                async with self.session.get(url, headers={"User-Agent": USER_AGENT}) as resp:
                    if resp.status != 200:
                        raise AddonError(f"The download answered HTTP {resp.status}.")
                    async for chunk in resp.content.iter_chunked(64 * 1024):
                        total += len(chunk)
                        if total > MAX_DOWNLOAD:
                            raise AddonError(
                                f"That file is over {MAX_DOWNLOAD // (1024 * 1024)} MB; not installed.")
                        digest.update(chunk)
                        fh.write(chunk)
            if digest.hexdigest() != sha512:
                raise AddonError("The file did not match the hash Modrinth published; not installed.")
            os.replace(tmp, dest)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise


class Context:
    """What an install needs to know about the server it is installing into."""

    def __init__(self, server_type: str, version: str, server_dir: Path,
                 level_name: str, packs_dir: Path, worlds_dir: Path | None = None):
        self.server_type = (server_type or "").lower()
        self.version = version
        self.server_dir = Path(server_dir)
        self.level_name = level_name or "world"
        self.packs_dir = Path(packs_dir)
        self.worlds_dir = worlds_dir


def _needed_by_worlds(ctx: Context, kind: str, name: str) -> list[str]:
    """The other worlds that offer this resource pack. All worlds share one
    folder of packs, and a world that asks players to take a pack turns away
    everybody when its file is gone."""
    if kind != "resourcepack" or not ctx.worlds_dir:
        return []
    out = []
    for props in sorted(Path(ctx.worlds_dir).glob("*/server.properties")):
        try:
            if props.parent.resolve() == ctx.server_dir.resolve():
                continue
            text = props.read_text(errors="replace").replace("\\:", ":")
        except OSError:
            continue
        if re.search(rf"^resource-pack=.*/pack/{re.escape(name)}\s*$", text, re.M):
            out.append(props.parent.name)
    return out


def refuse_shared(ctx: Context, kind: str, name: str) -> None:
    worlds = _needed_by_worlds(ctx, kind, name)
    if worlds:
        raise AddonError(f"This pack is needed by {'the world' if len(worlds) == 1 else 'the worlds'} "
                         f"{', '.join(worlds)}. All worlds share one folder of packs.")


async def search(client: Modrinth, ctx: Context, kind: str, query: str,
                 offset: int = 0) -> dict:
    params = search_params(kind, query, ctx.server_type, ctx.version, offset)
    data = await client.search(params)
    installed = read_manifest(ctx.server_dir)
    hits = [normalise_hit(h, kind, installed) for h in (data or {}).get("hits") or []
            if isinstance(h, dict) and h.get("project_id")]
    return {"kind": kind, "hits": hits, "total": int((data or {}).get("total_hits") or 0),
            "offset": int(params["offset"]), "game_version": ctx.version,
            "server_type": ctx.server_type}


async def search_all(client: Modrinth, ctx: Context, query: str, offset: int = 0) -> dict:
    """One list across every kind this server can run.

    Modrinth's facets cannot ask for "plugins for Paper OR data packs OR
    resource packs" in one query (the loader filter would apply to all of
    them), so each kind is its own search, run together and merged
    round-robin: one result from each kind in turn, so the first screen
    holds the best of each rather than twenty plugins and a scroll to
    reach the first data pack. A kind that fails is skipped and said; it
    is not a reason the rest show nothing.
    """
    import asyncio

    kinds = kinds_for(ctx.server_type)
    answers = await asyncio.gather(
        *(search(client, ctx, k, query, offset) for k in kinds), return_exceptions=True)
    lists, total, failed = [], 0, []
    for kind, ans in zip(kinds, answers):
        if isinstance(ans, BaseException):
            failed.append(KIND_LABELS[kind])
            continue
        lists.append(ans["hits"])
        total += ans["total"]
    hits: list[dict] = []
    for i in range(max((len(x) for x in lists), default=0)):
        for x in lists:
            if i < len(x):
                hits.append(x[i])
    has_more = any(len(x) >= PAGE_SIZE for x in lists)
    if failed and not hits:
        raise AddonError(f"Modrinth did not answer for {', '.join(failed)}.")
    return {"kind": "all", "hits": hits, "total": total, "offset": offset,
            "next_offset": offset + PAGE_SIZE, "has_more": has_more,
            "failed": failed, "game_version": ctx.version, "server_type": ctx.server_type}


async def install(client: Modrinth, ctx: Context, project_id: str, kind: str,
                  _depth: int = 0, _seen: set | None = None,
                  required_by: str = "") -> list[dict]:
    """Install one project and its required dependencies; what was written.

    Returns one row per file written, dependencies first, so the caller can
    say exactly what landed. An already-installed dependency is left alone;
    the project that was asked for is always re-resolved, which is how an
    update happens.
    """
    if not PROJECT_ID.match(project_id or ""):
        raise AddonError("That is not a Modrinth project id.")
    if kind not in kinds_for(ctx.server_type):
        raise AddonError(
            f"This server runs {ctx.server_type or 'an unknown server type'}, "
            f"which cannot load {KIND_LABELS.get(kind, kind).lower()}.")
    seen = _seen if _seen is not None else set()
    if project_id in seen:
        return []
    seen.add(project_id)

    project = await client.project(project_id)
    if _depth and not published_as(project, kind):
        # A data pack may need a resource pack. Only the kinds that run no code
        # of their own come along this way.
        kind = next((k for k in ("datapack", "resourcepack") if published_as(project, k)), kind)
    if not published_as(project, kind):
        raise AddonError(
            f"{project.get('title') or project_id} is not published on Modrinth as "
            f"{KIND_SINGULAR.get(kind, kind)}.")
    if kind == "mod" and project.get("client_side") == "required":
        raise AddonError(
            f"{project.get('title')} has to be installed on every player's device too, "
            "so Bedrock and iPad players could never join with it.")
    loaders = loaders_for(kind, ctx.server_type)
    versions = await client.versions(project["id"], loaders, ctx.version)
    chosen = pick_version(versions, loaders, ctx.version)
    if chosen is None:
        raise AddonError(
            f"{project.get('title') or project_id} has no build for "
            f"{ctx.server_type} {ctx.version or ''}".rstrip() + ".")

    written: list[dict] = []
    requires = []
    if _depth < MAX_DEPENDENCY_DEPTH:
        manifest = read_manifest(ctx.server_dir)
        for dep in chosen.get("dependencies") or []:
            dep_id = (dep or {}).get("project_id")
            if dep.get("dependency_type") != "required" or not dep_id:
                continue
            requires.append(dep_id)
            if dep_id in manifest:
                continue
            written += await install(client, ctx, dep_id, kind, _depth + 1, seen,
                                     required_by=project.get("title") or project_id)

    f = primary_file(chosen)
    dest_dir = destination(kind, ctx.server_dir, ctx.level_name, ctx.packs_dir)
    filename = safe_filename(f.get("filename"), project.get("slug"), kind)
    if kind == "resourcepack" and not filename.endswith(".zip"):
        filename = safe_filename("", project.get("slug"), kind)
    target = dest_dir / filename
    manifest = read_manifest(ctx.server_dir)
    old = manifest.get(project["id"])
    await client.download(f["url"], target, (f.get("hashes") or {}).get("sha512", ""))
    if old and old.get("file") and old.get("file") != filename:
        # An update with a new file name: the old jar would load beside the
        # new one and Paper would disable one of them at random.
        # A pack another world still offers stays.
        old_name = os.path.basename(old["file"])
        if not _needed_by_worlds(ctx, kind, old_name):
            (dest_dir / old_name).unlink(missing_ok=True)

    row = {
        "title": project.get("title") or project_id,
        "slug": project.get("slug") or "",
        "kind": kind,
        "file": filename,
        "version": chosen.get("version_number") or "",
        "version_id": chosen.get("id") or "",
        "icon": project.get("icon_url") or "",
        "installed_at": int(time.time()),
        "requires": requires,
        # Empty when somebody asked for it by name — including a library
        # they later chose on purpose — so the list can tell what was
        # chosen from what came along.
        "required_by": required_by,
    }
    manifest[project["id"]] = row
    write_manifest(ctx.server_dir, manifest)
    return written + [{"id": project["id"], **row}]


MAX_BATCH = 25


async def install_many(client: Modrinth, ctx: Context, items: list) -> list[dict]:
    """Install several projects, one after another; one result per request.

    Sequential on purpose: every install rewrites the one per-world
    manifest, and two at once would each write the other's row away. One
    failure does not stop the rest — a batch somebody picked from a list
    is a list of separate wishes, and the result says which landed.
    """
    if not isinstance(items, list) or not items:
        raise AddonError("Nothing was selected to add.")
    if len(items) > MAX_BATCH:
        raise AddonError(f"Add at most {MAX_BATCH} at a time.")
    results: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for item in items:
        pid = str((item or {}).get("id") or "").strip() if isinstance(item, dict) else ""
        kind = str((item or {}).get("kind") or "").strip() if isinstance(item, dict) else ""
        if (pid, kind) in seen:
            continue
        seen.add((pid, kind))
        try:
            rows = await install(client, ctx, pid, kind)
        except AddonError as exc:
            results.append({"id": pid, "kind": kind, "ok": False, "error": str(exc)})
            continue
        except Exception as exc:  # noqa: BLE001 — offline mid-batch, a timeout
            results.append({"id": pid, "kind": kind, "ok": False,
                            "error": f"The install did not finish ({type(exc).__name__})."})
            continue
        results.append({"id": pid, "kind": kind, "ok": True, "installed": rows})
    return results


def update_state(row: dict, versions: list, loaders: list[str], game_version: str) -> dict:
    """Whether a newer build than the installed one exists, from Modrinth's list.

    The newer build is the one an Update would install (`pick_version`, the
    same choice `install` makes), so what this says is what the button does.
    The installed build counts as current when it is that build, or when it
    is in the list and was published no earlier (somebody on a beta newer
    than the newest release is not offered a step back).

    Another build of the release that is installed is no update. It is
    `same_version`, a swap the row offers and nothing counts, when it suits
    this server better (`build` says which server it is for), and nothing to
    say when it does not. Only for a build that is in the list, which holds
    what runs on this Minecraft version: from any other, the same release is
    still `available`, with `same_release` for the row to say so.

    `build` and `from_build` are there when the two are builds for different
    servers ("paper", "spigot"), as far as the installed one says.
    """
    chosen = pick_version(versions, loaders, game_version)
    if chosen is None:
        return {"state": "none"}
    have_id = str(row.get("version_id") or "")
    have_num = str(row.get("version") or "")
    number = str(chosen.get("version_number") or "")
    if (have_id and chosen.get("id") == have_id) or (
            not have_id and have_num and number == have_num):
        return {"state": "current", "version": have_num}
    mine = next((v for v in versions or [] if isinstance(v, dict) and (
        (have_id and v.get("id") == have_id)
        or (not have_id and have_num and v.get("version_number") == have_num))), None)
    same = _release(mine or {"version_number": have_num}) == _release(chosen) != ""
    # Out of the list only its number can say which server it is for.
    build, from_build = (_build_name(v, loaders) for v in (chosen, mine or {"version_number": have_num}))
    builds = {"build": build, "from_build": from_build} if from_build and build != from_build else {}
    if mine and same and _loader_rank(mine, loaders) > _loader_rank(chosen, loaders):
        return {"state": "same_version", "version": number, "build": build, **builds}
    if mine and (same and have_num.lower() != number.lower()
                 or str(mine.get("date_published") or "") >= str(chosen.get("date_published") or "")):
        return {"state": "current", "version": have_num}
    return {"state": "available", "version": number, "same_release": same, **builds}


async def check_updates(client: Modrinth, ctx: Context) -> dict[str, dict]:
    """Each browser-added project in this world: up to date, or the newer build.

    One `versions` call per project (the call `install` makes), a few at a
    time. A project Modrinth did not answer for says so rather than failing
    the rest. Nothing is downloaded.
    """
    import asyncio

    manifest = read_manifest(ctx.server_dir)
    kinds = kinds_for(ctx.server_type)
    gate = asyncio.Semaphore(4)

    async def one(pid: str, row: dict) -> tuple[str, dict]:
        kind = row.get("kind", "")
        if kind not in kinds or not PROJECT_ID.match(pid):
            return pid, {"state": "none"}
        loaders = loaders_for(kind, ctx.server_type)
        async with gate:
            try:
                versions = await client.versions(pid, loaders, ctx.version)
            except Exception:  # noqa: BLE001 — offline, rate-limited, a timeout
                return pid, {"state": "unknown"}
        return pid, update_state(row, versions, loaders, ctx.version)

    pairs = await asyncio.gather(*(one(pid, row) for pid, row in manifest.items()))
    return dict(pairs)


def _owned_by_row(items: dict[str, dict], kind: str, name: str) -> str:
    """The project id whose manifest row owns this file, or ''."""
    for pid, row in items.items():
        if row.get("kind") == kind and os.path.basename(str(row.get("file") or "")) == name:
            return pid
    return ""


def _manual_target(ctx: Context, kind: str, name: str) -> Path:
    """The one entry a hand-installed add-on is, proven to sit in its own folder.

    The name only chooses an entry in the kind's destination: it may not
    hold a separator or `..`, the entry must be a regular file (or, for a
    data pack, a real folder), never a link, and its resolved parent must be
    the resolved destination. Anything a browser-installed add-on owns is
    refused here, because that goes through its manifest row.
    """
    if kind not in KINDS:
        raise AddonError("Say which kind it is: plugin, datapack, mod or resourcepack.")
    if (not name or name != os.path.basename(name) or "\\" in name or name.startswith(".")
            or name in (".", "..")):
        raise AddonError("That is not a file name in this world.")
    if kind != "datapack" and not SAFE_FILE.match(_on_name(kind, name)):
        raise AddonError("That is not a file name in this world.")
    if kind == "datapack" and _on_name(kind, name) in ("", ".", ".."):
        raise AddonError("That is not a file name in this world.")
    if _bundled(kind, name):
        raise AddonError(_bundled_why(kind, "removed"))
    if own := _own_plugin(ctx, kind, name):
        raise AddonError(own["keep_why"])
    if _owned_by_row(read_manifest(ctx.server_dir), kind, _on_name(kind, name)):
        raise AddonError("The browser installed that one; it is removed by its project id.")
    folder = entry_folder(ctx, kind, name)
    path = folder / name
    if path.is_symlink():
        raise AddonError("That is a link to somewhere else, so it is not removed from here.")
    if kind == "datapack" and not _is_datapack(path, _on_name(kind, name)):
        raise AddonError("That is not a data pack.")
    if not (path.is_file() or (kind == "datapack" and path.is_dir())):
        raise AddonError("That is not in this world any more.")
    if path.resolve().parent != folder.resolve():
        raise AddonError("That is not inside this world's folder, so it is not removed.")
    return path


def remove_manual(ctx: Context, kind: str, name: str, force: bool = False) -> dict:
    """Delete one hand-installed add-on and nothing else; the manifest stays as it is."""
    path = _manual_target(ctx, kind, name)
    if not force:
        refuse_shared(ctx, kind, name)
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()
    return {"id": f"{kind}:{name}", "title": _title_from_file(_on_name(kind, name)), "kind": kind,
            "file": name, "file_removed": True, "source": "manual"}


def _find_manual(ctx: Context, ref: str) -> tuple[str, str]:
    """(kind, file) for a list key `kind:file`, or a bare file name in one folder."""
    if ":" in ref:
        kind, _, name = ref.partition(":")
        return kind, name
    where = [k for k in KINDS
             if ref == os.path.basename(ref) and ref not in ("", ".", "..")
             and (destination(k, ctx.server_dir, ctx.level_name, ctx.packs_dir) / ref).exists()]
    if len(where) == 1:
        return where[0], ref
    if where:
        raise AddonError(f"{ref} is in more than one place ({', '.join(where)}); "
                         f"use kind:{ref} to say which.")
    raise AddonError("That add-on is not installed in this world.")


def remove(ctx: Context, ref: str, force: bool = False) -> dict:
    """Take one add-on out of this world, or refuse and say what needs it.

    `ref` is a browser-installed add-on's project id, or the key the list
    gives an item (`kind:file`) or its bare file name. A file the browser
    installed is always removed through its manifest row, with the
    dependency check; a hand-installed one is deleted as that one entry.
    """
    items = read_manifest(ctx.server_dir)
    project_id = ref
    if project_id not in items:
        kind, name = _find_manual(ctx, ref)
        project_id = _owned_by_row(items, kind, _on_name(kind, name))
        if not project_id:
            return remove_manual(ctx, kind, name, force)
    row = items[project_id]
    users = needed_by(items, project_id)
    if users and not force:
        raise AddonError(f"{row.get('title')} is needed by {', '.join(users)}; remove that first.")
    kind = row.get("kind", "")
    dest = destination(kind, ctx.server_dir, ctx.level_name, ctx.packs_dir)
    off = off_folder(kind, ctx.server_dir, ctx.level_name, ctx.packs_dir)
    name = os.path.basename(str(row.get("file") or ""))
    if not force:
        refuse_shared(ctx, kind, name)
    removed = False
    if name and SAFE_FILE.match(name):
        for path in (dest / name, off / (name + OFF_SUFFIX)):
            if path.is_file() and not path.is_symlink():
                path.unlink()
                removed = True
    items.pop(project_id, None)
    write_manifest(ctx.server_dir, items)
    return {"id": project_id, "title": row.get("title"), "kind": row.get("kind"),
            "file": name, "file_removed": removed}


def installed(ctx: Context) -> list[dict]:
    """Every add-on this world's record holds, and whether its file is there."""
    items = read_manifest(ctx.server_dir)
    out = []
    for pid, row in sorted(items.items(), key=lambda kv: str(kv[1].get("title", "")).lower()):
        kind = row.get("kind", "")
        dest = destination(kind, ctx.server_dir, ctx.level_name, ctx.packs_dir)
        out.append({"id": pid, **row, "reach": REACH.get(kind, ""),
                    "present": (dest / os.path.basename(str(row.get("file") or ""))).is_file(),
                    "needed_by": needed_by(items, pid)})
    return out


# ---------------------------------------------------------------------------
# One list of everything in this world
# ---------------------------------------------------------------------------
# What the add-on itself installs so Bedrock, iPad and console players can
# join. Shown, so the list is the whole truth about the world, but never
# offered for removal: taking one out is how every iPad stops connecting.
BUNDLED_PREFIXES = ("geyser", "floodgate", "viaversion", "viabackwards")
# On Fabric they are mods, under the names install-bedrock-support.sh gives
# them; a Geyser somebody put into mods/ themselves is an add-on like any other.
BUNDLED_MODS = {"geyser-fabric.jar": "geyser", "floodgate-fabric.jar": "floodgate",
                "fabric-api-for-geyser.jar": "fabric-api"}
# Folders the server writes into datapacks/ itself; left off the list.
BUNDLED_DATAPACKS = {"bukkit", "paper", "vanilla", "file"}

STATUS_TEXT = {
    "active": "Enabled",
    "restart": "Restart the server to turn it on",
    "next_start": "Turns on when the server starts",
    "unused": "Not in use",
    "off": "Turned off",
}


def _on_name(kind: str, name: str) -> str:
    """The file name a plugin or mod has when it is on (`X.jar` for `X.jar.disabled`)."""
    if kind in ("plugin", "mod") and name.endswith(".jar" + OFF_SUFFIX):
        return name[: -len(OFF_SUFFIX)]
    if kind == "datapack" and name.endswith(OFF_SUFFIX):
        return name[: -len(OFF_SUFFIX)]
    return name


def _is_datapack(path: Path, on_name: str) -> bool:
    """A folder or a .zip that is not one the server writes itself."""
    return on_name.lower() not in BUNDLED_DATAPACKS and (
        path.is_dir() or on_name.lower().endswith(".zip"))


def set_enabled(ctx: Context, kind: str, name: str, on: bool) -> dict:
    """Turn one plugin, mod or data pack off, or on again; nothing is deleted.

    A plugin or mod is renamed `X.jar` to `X.jar.disabled`; a data pack
    moves from `datapacks/` to `datapacks-off/` under the same suffix. The
    name only picks an entry in the kind's own folder, and the same proofs
    as a removal hold: a plain name, never a link, inside that folder, and
    never one of the plugins the add-on installs itself.
    """
    if kind not in ("plugin", "mod", "datapack"):
        raise AddonError("Only a plugin, a mod or a data pack can be turned off.")
    on_name = _on_name(kind, name)
    if (not name or name != os.path.basename(name) or "\\" in name or name.startswith(".")
            or on_name in ("", ".", "..")
            or (kind != "datapack" and not SAFE_FILE.match(on_name))):
        raise AddonError("That is not a file name in this world.")
    if _bundled(kind, on_name):
        raise AddonError(_bundled_why(kind, "turned off"))
    if not on and (own := _own_plugin(ctx, kind, name)):
        raise AddonError(own["keep_why"])
    is_off = name.endswith(OFF_SUFFIX)
    if kind != "datapack" and not is_off and not name.endswith(".jar"):
        raise AddonError("That is not a plugin file.")
    if is_off == (not on):
        raise AddonError("It is already turned off." if is_off else "It is already on.")
    folder = entry_folder(ctx, kind, name)
    path = folder / name
    if path.is_symlink() or not (path.is_file() or (kind == "datapack" and path.is_dir())):
        raise AddonError("That is not in this world any more.")
    if kind == "datapack" and not _is_datapack(path, on_name):
        raise AddonError("That is not a data pack.")
    if path.resolve().parent != folder.resolve():
        raise AddonError("That is not inside this world's folder.")
    if kind == "datapack":
        dest = destination(kind, ctx.server_dir, ctx.level_name, ctx.packs_dir)
        target = dest / on_name if on else \
            off_folder(kind, ctx.server_dir, ctx.level_name, ctx.packs_dir) / (name + OFF_SUFFIX)
    else:
        target = folder / (on_name if on else name + OFF_SUFFIX)
    if target.exists() or target.is_symlink():
        raise AddonError(f"There is already a file called {target.name} beside it.")
    target.parent.mkdir(parents=True, exist_ok=True)
    os.replace(path, target)
    return {"kind": kind, "file": target.name, "on": on}


# Plugins that should not both run, as (remove, keep, what both do) by the name
# each declares, lower case, letters and digits only. With nothing in the
# third place they break each other when both load, because the kept one
# already does the other's job; with something there both work, and the pair
# is advice. The panel names both in one notice at the top of the list (turn
# the first off, or keep both); nothing is changed for the owner, and a pair
# with one of them turned off is no conflict. What the third place says stands
# only while neither has logged that it could not save (addon_facts.py): then
# the notice says that instead, and offers to turn off the one that fails.
CONFLICTS: tuple[tuple[str, str, str], ...] = (
    # FastAsyncWorldEdit carries WorldEdit's commands and API itself.
    ("worldedit", "fastasyncworldedit", ""),
    ("stellarprotect", "coreprotect", "write down every block that is changed"),
)


# What to use in place of a plugin that says it could not save its records, by
# the name it declares: the one CONFLICTS keeps, as Modrinth's search finds it.
# Every release of StellarProtect up to 2.0.3 writes from several threads over
# one SQLite connection without a lock, so its batches fail and are lost.
INSTEAD = {"stellarprotect": "CoreProtect"}


def _ident(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def mark_conflicts(items: list[dict]) -> None:
    """Give each row of a known-conflicting pair `conflict`: the other row's
    title, which of the two to remove, and which could not save what they
    write down (`unsaved`). Read per kind, so a plugin never conflicts with a
    mod of the same name."""
    for remove, keep, both in CONFLICTS:
        for kind in ("plugin", "mod"):
            rows = [it for it in items if it["kind"] == kind and it["status"] != "off"]
            gone = [it for it in rows if it.get("name_key") == remove]
            kept = [it for it in rows if it.get("name_key") == keep]
            if not (gone and kept):
                continue
            unsaved = [it["title"] for it in (kept[0], gone[0]) if both and it.get("log_unsaved")]
            if unsaved == [kept[0]["title"]]:
                gone, kept = kept, gone
            for it in gone:
                it["conflict"] = {"with": kept[0]["title"], "remove": it["title"],
                                  "keep": kept[0]["title"], "remove_this": True,
                                  "both": both, "unsaved": unsaved}
            for it in kept:
                it["conflict"] = {"with": gone[0]["title"], "remove": gone[0]["title"],
                                  "keep": it["title"], "remove_this": False,
                                  "both": both, "unsaved": unsaved}


def _bundled(kind: str, name: str) -> bool:
    low = name.lower()
    if kind == "plugin":
        return low.startswith(BUNDLED_PREFIXES)
    if kind == "mod":
        return low in BUNDLED_MODS
    if kind == "datapack":
        return low in BUNDLED_DATAPACKS
    return False


def _bundled_why(kind: str, done: str) -> str:
    if kind == "datapack":
        return f"That folder is the server's own, not a data pack, so it is not {done} from here."
    return ("That plugin is what lets Bedrock, iPad and console players join, "
            f"so it is not {done} from here.")


# BRUH Sight, the add-on's own plugin. run.sh (install_sight) copies it into
# plugins/ at every start on these servers, so a turn-off or a removal would
# not last, and until then the companion would see only the saved world. On
# any other server a copy left behind is a file like the rest.
OWN_PLUGIN = "BruhSight.jar"
OWN_PLUGIN_SERVERS = ("paper", "purpur")


def _own_plugin(ctx: Context, kind: str, name: str) -> dict:
    """What the list says about the add-on's own plugin, in the fields of
    datapack_origins; {} for everything else."""
    if (kind != "plugin" or ctx.server_type not in OWN_PLUGIN_SERVERS
            or _on_name(kind, name) != OWN_PLUGIN):
        return {}
    return {"source": "addon", "by": "BRUH Minecraft", "title": "BRUH Sight",
            "runs": "lets this panel and the companion see the game as it is now",
            "keep_why": "BRUH Minecraft puts this back at every start, so it is "
                        "not turned off or removed here."}


def _removable(ctx: Context, kind: str, name: str) -> bool:
    """Whether remove() would delete this hand-installed entry; offered only then."""
    try:
        _manual_target(ctx, kind, name)
    except AddonError:
        return False
    return True


# Who made a data pack and what it does, from records, never from its name.
# A pack's own pack.mcmeta may carry a `bruh` object beside `pack` (the game
# reads only the sections it knows): {"by", "title", "runs", "stops"}. The
# add-on's own companion pack carries one; the scripts written through Home
# Assistant are known from `.bruh-scripts.json` (worldscripts.pack_origins).
MARKER_FIELDS = ("by", "title", "runs", "stops")


def _one_line(value, limit: int = 200) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _mcmeta_bytes(path: Path) -> bytes | None:
    try:
        if path.is_dir():
            meta = path / "pack.mcmeta"
            if meta.is_symlink() or not meta.is_file() or meta.stat().st_size > 65536:
                return None
            return meta.read_bytes()
        if path.suffix.lower() in (".zip", OFF_SUFFIX) and path.is_file():
            import zipfile
            with zipfile.ZipFile(path) as zf:
                info = zf.getinfo("pack.mcmeta")
                if info.file_size > 65536:
                    return None
                return zf.read(info)
    except Exception:  # noqa: BLE001 — unreadable, no such entry, a bad zip: no marker
        return None
    return None


def pack_marker(path: Path) -> dict:
    """The `bruh` object in a data pack's pack.mcmeta, each field one line."""
    raw = _mcmeta_bytes(path)
    if raw is None:
        return {}
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return {}
    marker = data.get("bruh") if isinstance(data, dict) else None
    if not isinstance(marker, dict):
        return {}
    return {k: _one_line(marker.get(k)) for k in MARKER_FIELDS if _one_line(marker.get(k))}


def datapack_origins(ctx: "Context", scripts: dict[str, dict] | None,
                     shipped: Path | None = None) -> dict[str, dict]:
    """Per data pack folder in this world, who made it and what stops without it.

    `scripts` is worldscripts.pack_origins: the scripts written through Home
    Assistant, by folder, from their record. `shipped` is the folder of
    packs this add-on installs itself: a world's pack whose pack.mcmeta is
    byte for byte the shipped one is the add-on's, and the add-on puts it
    back, so it is neither turned off nor removed from the list.
    """
    out: dict[str, dict] = {}
    for folder, row in (scripts or {}).items():
        names = [str(n) for n in row.get("functions") or []]
        if not names:
            continue
        spoken = [n.replace("_", " ").replace("-", " ") for n in names]
        listed = spoken[0] if len(spoken) == 1 else (
            ", ".join(spoken[:-1]) + " and " + spoken[-1])
        by = [b for b in row.get("by") or [] if b]
        out[folder] = {
            "source": "scripts",
            "by": " and ".join(by) if by else "",
            "title": "World scripts",
            "runs": f"runs {listed}",
            "stops": (f"{listed[0].upper() + listed[1:]} "
                      f"{'stops' if len(names) == 1 else 'stop'} working: anything in "
                      "the game that runs "
                      f"{'it' if len(names) == 1 else 'them'} (a command block, a "
                      "button) does nothing."),
        }
    if shipped and Path(shipped).is_dir():
        dest = destination("datapack", ctx.server_dir, ctx.level_name, ctx.packs_dir)
        for src in sorted(p for p in Path(shipped).iterdir() if p.is_dir()):
            mine = _mcmeta_bytes(src)
            if mine is not None and _mcmeta_bytes(dest / src.name) == mine:
                out[src.name] = {
                    **out.get(src.name, {}), "source": "addon",
                    "keep_why": "BRUH Minecraft puts this back in every world, so it is "
                                "not turned off or removed here.",
                }
    return out


def _title_from_file(name: str) -> str:
    stem = re.sub(r"\.(jar|zip)$", "", name, flags=re.I)
    return re.sub(r"[-_]+", " ", stem).strip() or name


# A plugin's data is worth a word on its row from this size on.
DATA_WORTH_SAYING = 100 * 2**20


def _plugin_facts(facts: dict, declared: dict, file: str, status: str) -> dict:
    """How much room this plugin's data takes, once that is a lot, and what it
    complained about since the server started, if this file is the one that
    was loaded then. That its records were not saved (`log_unsaved`) stays
    true when a new file waits for the restart."""
    name = declared.get("name") or ""
    size = (facts.get("data") or {}).get(_ident(name), 0) if name else 0
    log = facts.get("log")
    said = log.about(name, declared.get("version") or "", file) if log else {}
    shown = said if status in ("active", "next_start") else {}
    return {"data_bytes": size if size >= DATA_WORTH_SAYING else 0,
            "log_lines": [{"text": t, "times": n} for t, n in (shown.get("lines") or {}).items()],
            "log_count": shown.get("count", 0),
            "log_unsaved": said.get("unsaved", False)}


def world_contents(ctx: Context, *, running: bool, started_at: float | None,
                   active_pack: str, changes: list[dict] | None = None,
                   origins: dict[str, dict] | None = None,
                   facts: dict | None = None) -> dict:
    """Every plugin, mod, data pack and resource pack this world has.

    Read off the folders rather than the browser's record, because a jar
    put there by hand, by the add-on's `plugins:` option or by an older
    panel is still in the world — a list showing only what the browser
    added is the screen that says "nothing here" about a world full of
    things. The record supplies the title, version and update/remove
    rules for what it knows about.

    Status is the answer to "do I need to restart": a plugin or mod whose
    file is newer than the server's launch is not loaded yet, a data pack
    is live (the panel reloads them), and a resource pack is offered to
    players only once the server has restarted onto it. `changes` is the
    panel's own log of what it did since the launch, which is the only way
    a removal — a file that is no longer there — can be listed at all.

    A data pack says who made it when a record does (`origins`, from
    datapack_origins, and the pack's own pack.mcmeta marker); with no
    record it is one added outside the panel.

    `facts` is what addon_facts.py found out: `packs_off`, the data packs the
    world itself has switched off (they are in their folder, so the list
    would call them enabled); `data`, bytes per plugin; and `log`, its
    LogComplaints. What is missing from it is not known, and nothing is said.
    """
    facts = facts or {}
    packs_off = facts.get("packs_off") or set()
    manifest = read_manifest(ctx.server_dir)
    by_file = {(row.get("kind"), row.get("file")): (pid, row) for pid, row in manifest.items()}
    pending = list(changes or [])
    pack_changed = any(c.get("kind") == "resourcepack" for c in pending)
    items: list[dict] = []

    def status_for(kind: str, path: Path) -> str:
        if kind in ("plugin", "mod", "datapack") and path.name.endswith(OFF_SUFFIX):
            return "off"
        if kind == "datapack" and path.name in packs_off:
            return "off"
        if kind == "resourcepack":
            if path.name != active_pack:
                return "unused"
            if not running:
                return "next_start"
            return "restart" if pack_changed else "active"
        if not running:
            return "next_start"
        if kind == "datapack":
            return "active"
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return "active"
        return "restart" if started_at and mtime > started_at else "active"

    sources: list[tuple[str, Path, str]] = []
    if "plugin" in kinds_for(ctx.server_type) or (ctx.server_dir / "plugins").is_dir():
        sources.append(("plugin", ctx.server_dir / "plugins", "*.jar"))
        sources.append(("plugin", ctx.server_dir / "plugins", "*.jar" + OFF_SUFFIX))
    if "mod" in kinds_for(ctx.server_type) or (ctx.server_dir / "mods").is_dir():
        sources.append(("mod", ctx.server_dir / "mods", "*.jar"))
        sources.append(("mod", ctx.server_dir / "mods", "*.jar" + OFF_SUFFIX))
    sources.append(("datapack",
                    destination("datapack", ctx.server_dir, ctx.level_name, ctx.packs_dir), "*"))
    sources.append(("datapack",
                    off_folder("datapack", ctx.server_dir, ctx.level_name, ctx.packs_dir),
                    "*" + OFF_SUFFIX))
    sources.append(("resourcepack", ctx.packs_dir, "*.zip"))

    for kind, folder, pattern in sources:
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob(pattern), key=lambda p: p.name.lower()):
            if path.name.startswith("."):
                continue
            if kind == "datapack" and (path.is_symlink()
                                       or not _is_datapack(path, _on_name(kind, path.name))):
                continue  # the server's own folders are not add-ons anybody chose
            if kind != "datapack" and not path.is_file():
                continue
            pid, row = by_file.get((kind, _on_name(kind, path.name)), ("", {}))
            if not row and _bundled(kind, path.name):
                continue  # listed under Server software, with its version
            declared = plugin_meta(path) if kind in ("plugin", "mod") else {}
            status = status_for(kind, path)
            origin = _own_plugin(ctx, kind, path.name)
            if kind == "datapack" and not row:
                origin = {**pack_marker(path),
                          **(origins or {}).get(_on_name(kind, path.name), {})}
                if origin.get("source") == "addon" and not origin.get("by"):
                    origin["by"] = "BRUH Minecraft"
            kept = bool(origin.get("keep_why"))
            items.append({
                "key": f"{kind}:{path.name}",
                "kind": kind,
                "kind_label": KIND_SINGULAR[kind].split(" ", 1)[1].capitalize(),
                "file": path.name,
                "id": pid,
                "title": (row.get("title") or origin.get("title") or declared.get("name")
                          or _title_from_file(_on_name(kind, path.name))),
                "version": row.get("version") or declared.get("version") or "",
                "icon": row.get("icon") or "",
                "source": "browser" if row else (
                    origin.get("source") or ("marker" if origin.get("by") else "manual")),
                "made_by": origin.get("by", ""),
                "runs": origin.get("runs", ""),
                "stops": origin.get("stops", ""),
                "keep_why": origin.get("keep_why", ""),
                "required_by": row.get("required_by") or "",
                "needed_by": needed_by(manifest, pid) if pid else [],
                "status": status,
                "status_text": STATUS_TEXT[status],
                "off_in_world": status == "off" and kind == "datapack"
                and path.name in packs_off,
                **(_plugin_facts(facts, declared, path.name, status)
                   if kind == "plugin" else {}),
                "removable": not kept and (bool(row) or _removable(ctx, kind, path.name)),
                "updatable": bool(pid) and status != "off",
                "can_turn_off": (kind in ("plugin", "mod", "datapack") and not kept
                                 and not _bundled(kind, _on_name(kind, path.name))),
                "reach": REACH[kind],
                "name_key": _ident(declared.get("name") or row.get("title") or ""),
                "instead": INSTEAD.get(_ident(declared.get("name") or "")) or "",
            })

    mark_conflicts(items)
    order = {"restart": 0, "next_start": 1, "active": 2, "unused": 3, "off": 4}
    kind_order = {k: i for i, k in enumerate(KINDS)}
    items.sort(key=lambda it: (kind_order[it["kind"]], order[it["status"]],
                               it["title"].lower()))
    restart = running and (any(it["status"] == "restart" for it in items) or bool(pending))
    return {"items": items, "running": running, "restart_needed": restart,
            "changes": pending}


# ---------------------------------------------------------------------------
# Server software: the server itself and the crossplay plugins under it
# ---------------------------------------------------------------------------
RELEASE_RE = re.compile(r"^\d+\.\d+(?:\.\d+)?$")
PAPER_FILL = os.environ.get("PAPER_FILL_API", "https://fill.papermc.io/v3/projects")
PURPUR_API = os.environ.get("PURPUR_API", "https://api.purpurmc.org/v2/purpur")
VANILLA_API = os.environ.get(
    "VANILLA_API", "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json")
FABRIC_API = os.environ.get("FABRIC_META_API", "https://meta.fabricmc.net/v2/versions/game")
FORGE_API = os.environ.get(
    "FORGE_API", "https://files.minecraftforge.net/net/minecraftforge/forge/promotions_slim.json")
COMPONENT_NAMES = {
    "geyser": "Geyser", "floodgate": "Floodgate",
    "viaversion": "ViaVersion", "viabackwards": "ViaBackwards",
    "fabric-api": "Fabric API",
}
COMPONENT_NOTES = {
    "geyser": "Lets Bedrock players (iPad, phone, console) join.",
    "floodgate": "Lets Bedrock players join without a Java account.",
    "viaversion": "Lets players on newer Minecraft versions join.",
    "viabackwards": "Lets players on older Minecraft versions join.",
    "fabric-api": "Geyser needs it.",
}


def version_key(v: str) -> tuple:
    return tuple(int(x) for x in v.split("."))


def release_versions(raw) -> list[str]:
    """Release-shaped versions, newest first, from a v3 object or a flat list.

    `26.2` is a release and `26.3-rc-3` is not: Minecraft numbers its
    releases by year from 26.1 on, so `1.x` is no longer the shape of one.
    """
    if isinstance(raw, dict):
        raw = [v for vs in raw.values() if isinstance(vs, list) for v in vs]
    vs = {str(v) for v in raw or [] if RELEASE_RE.match(str(v))}
    return sorted(vs, key=version_key, reverse=True)


def plugin_meta(jar: Path) -> dict:
    """The name and version a jar declares about itself, as far as it says.

    Bukkit/Paper plugins carry `plugin.yml` / `paper-plugin.yml`; Fabric
    mods carry `fabric.mod.json`. A jar that says nothing gets {} and the
    list falls back to its file name.
    """
    try:
        info = Path(jar).stat()
    except OSError:
        return {}
    return dict(_read_plugin_meta(str(jar), info.st_mtime_ns, info.st_size))


@functools.lru_cache(maxsize=256)
def _read_plugin_meta(jar: str, _mtime: int, _size: int) -> dict:
    """plugin_meta, once per file: the list is asked for every few seconds."""
    import zipfile
    out: dict[str, str] = {}
    try:
        with zipfile.ZipFile(jar) as zf:
            names = set(zf.namelist())
            for name in ("paper-plugin.yml", "plugin.yml"):
                if name not in names:
                    continue
                text = zf.read(name).decode("utf-8", "replace")[:65536]
                for field in ("name", "version"):
                    m = re.search(rf"^{field}:\s*['\"]?([^'\"\n#]+)", text, re.M)
                    if m and field not in out:
                        out[field] = m.group(1).strip()[:80]
                break
            if not out and "fabric.mod.json" in names:
                data = json.loads(zf.read("fabric.mod.json").decode("utf-8", "replace"))
                if isinstance(data, dict):
                    out = {k: str(data[k])[:80] for k in ("name", "version") if data.get(k)}
    except (OSError, ValueError, zipfile.BadZipFile):
        # A jar that cannot be read says nothing about itself; the list
        # falls back to its file name rather than failing the whole screen.
        return {}
    return out


def plugin_version(jar: Path) -> str:
    """The version a plugin jar declares, or ""."""
    return plugin_meta(jar).get("version", "")


CHECKS_NAME = ".bruh-checks.json"  # written by scripts/note-check.py
CHECK_RESULTS = ("updated", "current", "kept", "failed", "missing")


def _last_check(checks: dict, jar: str) -> dict:
    """When a newer build of this jar was last looked for and what came of
    it, as the installer wrote it down; {} when no installer has looked."""
    row = checks.get(jar)
    if not isinstance(row, dict) or row.get("result") not in CHECK_RESULTS:
        return {}
    try:
        return {"at": int(row["checked_at"]), "result": row["result"],
                "why": str(row.get("why") or "")[:200]}
    except (KeyError, TypeError, ValueError):
        return {}


def bedrock_ready(server_dir: Path, server_type: str) -> bool:
    """Whether tablets, phones and consoles can join: Geyser is where this
    server loads it from, and Floodgate too when it is to sign the players in
    (Geyser stops itself without it). Geyser's own folder says nothing: its
    settings are written, and stay, whether or not it could be downloaded."""
    server_dir, st = Path(server_dir), (server_type or "").lower()
    if st in PLUGIN_LOADERS:
        jars, config = server_dir / "plugins", server_dir / "plugins" / "Geyser-Spigot"
    elif st in MOD_LOADERS:
        jars, config = server_dir / "mods", server_dir / "config" / "Geyser-Fabric"
    else:
        return False
    names = [p.name.lower() for p in jars.glob("*.jar")]
    try:
        auth = re.search(r"^\s*auth-type:\s*['\"]?([a-z]+)", (config / "config.yml").read_text(
            encoding="utf-8", errors="replace"), re.M)
    except OSError:
        auth = None
    needed = ["geyser"] + (["floodgate"] if auth and auth.group(1) == "floodgate" else [])
    return all(any(n.startswith(need) for n in names) for need in needed)


def components(server_dir: Path) -> list[dict]:
    """The crossplay plugins and mods the add-on installs, with their versions,
    and when each was last looked up. One that could not be downloaded has a
    row too, with the check that says so and no version."""
    out = []
    try:
        checks = json.loads((Path(server_dir) / CHECKS_NAME).read_text())
    except (OSError, ValueError):
        checks = {}
    checks = checks if isinstance(checks, dict) else {}
    jars = [*(Path(server_dir) / "plugins").glob("*.jar"),
            *(p for p in (Path(server_dir) / "mods").glob("*.jar")
              if p.name.lower() in BUNDLED_MODS)]
    there = {p.name for p in jars}
    gone = [Path(name) for name in checks
            if name not in there and _last_check(checks, name).get("result") == "missing"]
    for jar in sorted(jars + gone, key=lambda p: p.name.lower()):
        low = jar.name.lower()
        key = BUNDLED_MODS.get(low) or next(
            (k for k in BUNDLED_PREFIXES if low.startswith(k)), None)
        if not key:
            continue
        check = _last_check(checks, jar.name)
        if jar.name in there and check.get("result") == "missing":
            check = {}  # somebody has put it there since
        built = 0
        if jar.parent.name == "plugins" and check.get("result") in ("updated", "current"):
            # Fetched with the date it was published, which is no news of a check.
            try:
                built = int(jar.stat().st_mtime)
            except OSError:
                built = 0
        out.append({"key": key, "title": COMPONENT_NAMES[key],
                    "file": jar.name, "version": plugin_version(jar),
                    "built_at": built, "check": check or None,
                    "note": COMPONENT_NOTES.get(key, "")})
    return out


async def newest_server(session, server_type: str, current: str) -> dict:
    """The newest stable Minecraft version and the newest build of `current`.

    Paper and Folia publish a new Minecraft version with only alpha and beta
    builds for a while; "newest" here is the newest that has a STABLE one,
    which is what LATEST installs. Purpur has no channels, so its newest
    release-shaped version is its answer. For Vanilla, Fabric and Forge it is
    the version download-server.sh takes for LATEST, without a build: a new
    build of theirs comes at the next start.
    """
    st = (server_type or "").lower()
    headers = {"User-Agent": USER_AGENT}
    out: dict[str, Any] = {"checked": False, "newest_version": "", "newest_build": ""}

    async def get(url):
        async with session.get(url, headers=headers) as resp:
            if resp.status != 200:
                raise AddonError(f"HTTP {resp.status} from {url}")
            return await resp.json(content_type=None)

    def builds_of(data) -> list[dict]:
        rows = data.get("builds", []) if isinstance(data, dict) else data
        return [b for b in rows or [] if isinstance(b, dict)]

    if st in ("paper", "folia"):
        project = await get(f"{PAPER_FILL}/{st}")
        for cand in release_versions((project or {}).get("versions"))[:4]:
            builds = builds_of(await get(f"{PAPER_FILL}/{st}/versions/{cand}/builds"))
            if any(b.get("channel") == "STABLE" for b in builds):
                out["newest_version"] = cand
                break
        if current and RELEASE_RE.match(current):
            builds = builds_of(await get(f"{PAPER_FILL}/{st}/versions/{current}/builds"))
            stable = [b for b in builds if b.get("channel") == "STABLE"] or builds
            if stable:
                out["newest_build"] = str(max(int(b.get("id") or 0) for b in stable))
        out["checked"] = True
    elif st == "purpur":
        data = await get(PURPUR_API)
        newest = release_versions((data or {}).get("versions"))
        out["newest_version"] = newest[0] if newest else ""
        if current and RELEASE_RE.match(current):
            out["newest_build"] = str(((await get(f"{PURPUR_API}/{current}")).get("builds")
                                       or {}).get("latest") or "")
        out["checked"] = True
    elif st == "vanilla":
        out["newest_version"] = str((await get(VANILLA_API))["latest"]["release"])
        out["checked"] = True
    elif st == "fabric":
        out["newest_version"] = next(
            str(g["version"]) for g in await get(FABRIC_API) if g.get("stable"))
        out["checked"] = True
    elif st == "forge":
        promos = (await get(FORGE_API))["promos"]
        out["newest_version"] = [k.removesuffix("-recommended") for k in promos
                                 if k.endswith("-recommended")][-1]
        out["checked"] = True
    return out
