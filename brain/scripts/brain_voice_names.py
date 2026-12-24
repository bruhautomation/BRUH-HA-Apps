#!/usr/bin/env python3
"""The names a household says, for the voice prompt.

Speech-to-text writes down the word it knows, not the one that was said: a
person's name, an app's name or a nickname for a lamp arrives as something
that sounds like it, and a voice agent told no names has nothing to match it
to. This gathers the ones the house already holds, and `system_prompt` in
`brain_voice_context.py` says them, for the worker pool (which imports both)
and the classic listener (which runs both).

Four sources, each of which may fail without costing the others:

* **people** — Home Assistant's `person` entities, by name;
* **apps** — the installed apps from the repository brAIn itself came from,
  which are the ones voice has tools for;
* **aliases** — what an area or an entity is also called, from Home
  Assistant's registries. Said only for what is in the area map the agent is
  handed, so a thing that is not exposed to voice is not named to it either;
* **heard** — a name somebody corrected, and the words it was heard as
  (`remember_fact`'s `heard` and `name`), from the facts store.

They change rarely and sit in the SYSTEM prompt, which keys the pool's warm
spare: so they are gathered on a timer, never per request, and a source that
could not be read keeps what it last said rather than changing the prompt.

Stdlib only. Never raises into a turn.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
import urllib.request

SHARED_DIR = os.environ.get("BRAIN_SHARED_DIR", "/config/.brain")
NAMES_FILE = os.environ.get(
    "BRAIN_VOICE_NAMES", os.path.join(SHARED_DIR, "cache", "voice_names.json"))
STORAGE_DIR = os.environ.get("BRAIN_HA_STORAGE_DIR", "/config/.storage")
FACTS_FILE = os.environ.get("BRAIN_FACTS_FILE", os.path.join(
    os.environ.get("BRAIN_MEMORY_DIR", os.path.join(SHARED_DIR, "memory")),
    "facts.json"))
CORE_API = os.environ.get("BRAIN_CORE_API", "http://supervisor/core/api")
SUPERVISOR_API = os.environ.get("BRAIN_SUPERVISOR_API", "http://supervisor")

# How old the file may be before it is gathered again (the area map's).
TTL_S = 300
NAME_MAX = 60
MAX_HEARD = 30
KINDS = ("people", "apps", "areas", "entities", "heard")

_SPACE = re.compile(r"\s+")


def one_line(value) -> str:
    """A name as one short line, or "" for anything that is not one. A name
    cut in half is a different name, so a longer one is left out."""
    text = _SPACE.sub(" ", value).strip(' "') if isinstance(value, str) else ""
    return text if len(text) <= NAME_MAX else ""


def _unique(values) -> list[str]:
    seen: dict[str, str] = {}
    for value in values:
        name = one_line(value)
        if name:
            seen.setdefault(name.casefold(), name)
    return list(seen.values())


def _request(url: str, body: dict | None = None):
    req = urllib.request.Request(
        url, data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {os.environ.get('SUPERVISOR_TOKEN', '')}",
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode())


def people() -> list[str]:
    return _unique(_request(f"{CORE_API}/template", {
        "template": "{{ states.person | map(attribute='name') | list | to_json }}"}))


def apps() -> list[str]:
    """The installed apps that share brAIn's own repository, brAIn left out:
    a person talking to it is not naming an app."""
    mine = _request(f"{SUPERVISOR_API}/addons/self/info")["data"]
    listed = _request(f"{SUPERVISOR_API}/addons")["data"]["addons"]
    return _unique(row.get("name") for row in listed
                   if row.get("repository") == mine.get("repository")
                   and row.get("slug") != mine.get("slug"))


def _registry(name: str) -> dict:
    with open(os.path.join(STORAGE_DIR, name), encoding="utf-8") as fh:
        return json.load(fh)["data"]


def _aliases(row: dict) -> list[str]:
    """Core has kept an entity's aliases under two keys, the newer of which
    may hold a null for "its own name"."""
    return _unique([*(row.get("aliases_v2") or []), *(row.get("aliases") or [])])


def areas() -> list[list]:
    rows = [[one_line(a.get("name")), _aliases(a)]
            for a in _registry("core.area_registry")["areas"]]
    return [r for r in rows if r[0] and r[1]]


def entities() -> list[list]:
    rows = [[str(e.get("entity_id") or ""), _aliases(e)]
            for e in _registry("core.entity_registry")["entities"]]
    return [r for r in rows if r[0] and r[1]]


def heard() -> list[list]:
    """`[heard, name]` pairs, newest first. What the same words were last
    corrected to wins, and an unverified row is nobody's correction."""
    try:
        with open(FACTS_FILE, encoding="utf-8") as fh:
            rows = json.load(fh)
    except FileNotFoundError:
        return []
    rows = rows.get("facts") if isinstance(rows, dict) else rows
    out: dict[str, list] = {}
    for row in sorted((r for r in rows if isinstance(r, dict)
                       and isinstance(r.get("heard_as"), dict)
                       and not r.get("unverified")),
                      key=lambda r: r.get("ts") or 0, reverse=True):
        said, name = (one_line(row["heard_as"].get(k)) for k in ("heard", "name"))
        if said and name:
            out.setdefault(said.casefold(), [said, name])
    return list(out.values())[:MAX_HEARD]


def load(path: str = NAMES_FILE) -> dict:
    """What was last gathered, `{}` when nothing was."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def refresh(path: str = NAMES_FILE) -> dict:
    """Gather the names again, keeping a source's last answer when it could
    not be read, and store them."""
    names = load(path)
    for kind in KINDS:
        try:
            names[kind] = globals()[kind]()
        except Exception as exc:  # noqa: BLE001 — one source never costs the rest
            print(f"voice names: {kind} could not be read: {exc}", file=sys.stderr)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".voice_names.", suffix=".tmp",
                                   dir=os.path.dirname(path))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(names, fh, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError as exc:
        print(f"voice names: could not be stored: {exc}", file=sys.stderr)
    return names


def _cli(argv: list[str]) -> int:
    """`refresh`: gather and store. `show`: print the stored names as JSON,
    gathering them first when there are none; exit 3 when they are older
    than TTL_S, for the caller to refresh behind the turn."""
    verb = argv[0] if argv else ""
    if verb not in ("refresh", "show"):
        print("usage: brain_voice_names.py refresh|show", file=sys.stderr)
        return 2
    if verb == "refresh":
        refresh()
        return 0
    try:
        stale = time.time() - os.path.getmtime(NAMES_FILE) > TTL_S
    except OSError:
        stale = False
        refresh()
    print(json.dumps(load(), ensure_ascii=False))
    return 3 if stale else 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
