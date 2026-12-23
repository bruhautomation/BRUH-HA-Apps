"""A Minecraft world's restore gives back exactly the backup, or changes nothing.

It used to copy over a world that was still being saved, leave everything
newer in place, and answer that it had worked when nothing had been copied.
"""

import asyncio
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

PANEL = Path(__file__).resolve().parent.parent / "bruh-minecraft-server" / "panel"


@pytest.fixture(scope="module")
def server():
    before, path = dict(sys.modules), list(sys.path)
    sys.modules.setdefault("aiofiles", ModuleType("aiofiles"))
    sys.path.insert(0, str(PANEL))
    try:
        spec = importlib.util.spec_from_file_location("mc_server", PANEL / "server.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        yield module
    finally:
        sys.path[:] = path
        for name in set(sys.modules) - set(before):
            if not name.startswith("aiohttp"):
                del sys.modules[name]


def files(folder):
    return {str(p.relative_to(folder)): p.read_text() for p in sorted(folder.rglob("*")) if p.is_file()}


def write(folder, contents):
    for name, text in contents.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)


@pytest.fixture
def world(server, tmp_path, monkeypatch):
    """A backup from before the world was renamed, and the world as it is now."""
    live, backups = tmp_path / "live", tmp_path / "backups"
    repo = backups / "git"
    write(repo, {"Fun/level.dat": "then", "Fun/region/r.0.0.mca": "house",
                 "_config/server.properties": "level-name=Fun\n"})
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.org"]
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "backup"]):
        subprocess.run(git + args, check=True, capture_output=True)
    sha = subprocess.run(git + ["rev-parse", "HEAD"], check=True, capture_output=True, text=True)
    write(live, {"server.properties": "level-name=Ours\n", "Ours/level.dat": "now",
                 "Ours/region/r.0.0.mca": "burnt", "Ours/region/r.5.5.mca": "walked there later",
                 "Ours_nether/level.dat": "made later"})
    (tmp_path / "panel").mkdir()
    monkeypatch.setattr(server, "MC_SERVER_DIR", live)
    monkeypatch.setattr(server, "MC_BACKUP_DIR", backups)
    monkeypatch.setattr(server, "MC_PANEL_STATE", tmp_path / "panel")

    async def nothing():
        return None

    async def stopped(_why):
        return True

    monkeypatch.setattr(server, "_backup_before_restore", nothing)
    monkeypatch.setattr(server, "_stop_and_hold", stopped)
    return SimpleNamespace(live=live, sha=sha.stdout.strip(), before=files(live))


def restore(server, ref):
    answer = asyncio.run(server.api_restore(SimpleNamespace(match_info={"ref": ref})))
    return answer.status, json.loads(answer.text)


def test_the_world_is_the_backup_under_its_present_name(server, world):
    status, answer = restore(server, world.sha)
    assert (status, answer["ok"]) == (200, True)
    assert files(world.live) == {"server.properties": "level-name=Ours\n",
                                 "Ours/level.dat": "then", "Ours/region/r.0.0.mca": "house"}


def test_a_server_that_does_not_stop_keeps_its_world(server, world, monkeypatch):
    async def running(_why):
        return False

    monkeypatch.setattr(server, "_stop_and_hold", running)
    status, answer = restore(server, world.sha)
    assert status == 409 and "ok" not in answer
    assert files(world.live) == world.before


def test_a_backup_that_cannot_be_read_changes_nothing(server, world):
    status, answer = restore(server, "0" * 40)
    assert status == 409 and "ok" not in answer
    assert files(world.live) == world.before


def test_a_move_that_fails_puts_every_folder_back(server, world, monkeypatch):
    moves, rename = [], os.rename

    def full(src, dst):
        moves.append(src)
        if len(moves) == 3:     # the world is swapped, the nether is next
            raise OSError(28, "No space left on device")
        rename(src, dst)

    monkeypatch.setattr(server.os, "rename", full)
    status, answer = restore(server, world.sha)
    assert status == 500 and "ok" not in answer
    assert files(world.live) == world.before
