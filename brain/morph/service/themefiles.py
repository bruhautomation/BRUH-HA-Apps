"""Morph's looks as Home Assistant theme files, kept current in a house.

Each file in ``defaults/themes`` is put in ``/config/morph/themes`` once and
is the house's from then on: a file it deleted is never put back
(``.shipped`` remembers what was ever put here), and a value it changed is
never changed again. What it left as it came is Morph's, though, and a color
Morph made easier to read reached only houses set up later. So the text each
file came with is kept beside it (``.base/``), and an update changes the
values that still say what the base says, in place: comments, order and
quotes stay as the house has them.

The change is a commit of its own, so History names it and Undo takes it
back, and the new base goes in after it, never with it: with the old base
back too, the next start would bring back what somebody just undid.
"""
from __future__ import annotations

import hashlib
import logging

import yaml

import gitrepo
import paths

log = logging.getLogger("morph")

BASE, SHIPPED = ".base", ".shipped"  # beside the files, in themes/
# Every text these files were shipped with before a base was kept beside
# them (the start of its SHA-256), which is how the base of an older house is
# known in its own history. Complete: a house set up since has a base.
BEFORE = {"32585bf7ebca7d5d", "6339ceffb6f4a3bd", "89394e7ab168e70f",
          "08beb14e8cbd33b1", "2d77d10b5a3b36ce", "d87036108f7a7ddc"}


def _ours() -> list:
    return sorted((paths.DEFAULTS / "themes").glob("*.yaml"))


def _read(path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def leaves(text: str) -> dict[tuple, tuple[str, int, int]]:
    """Every value in a theme file by its place (theme, mode, variable):
    what it says, and where in the text it is written."""
    out: dict[tuple, tuple[str, int, int]] = {}

    def walk(node, at: tuple) -> None:
        if isinstance(node, yaml.MappingNode):
            for key, value in node.value:
                if isinstance(key, yaml.ScalarNode):
                    walk(value, (*at, key.value))
        elif isinstance(node, yaml.ScalarNode):
            out[at] = (node.value, node.start_mark.index, node.end_mark.index)

    walk(yaml.compose(text, Loader=yaml.SafeLoader), ())
    return out


def _says(text: str) -> dict[tuple, str]:
    return {at: v[0] for at, v in leaves(text).items()}


def _head(text: str) -> str:
    """The comment a file opens with."""
    lines = text.splitlines(keepends=True)
    n = next((i for i, ln in enumerate(lines) if not ln.startswith("#")), len(lines))
    return "".join(lines[:n])


def merge(house: str, base: str, new: str) -> tuple[str, dict[tuple, tuple[str, str]]]:
    """The house's file with Morph's newer values where it still said what
    Morph said, and what moved ({place: (was, is)}). Raises when a file does
    not read, or when the result would not say exactly that."""
    was, now = _says(base), leaves(new)
    mine = leaves(house)
    moved = {at: (value, now[at][0]) for at, (value, _, _) in mine.items()
             if at in now and value == was.get(at) and value != now[at][0]}
    if house == base:
        return new, moved
    text = house
    for at in sorted(moved, key=lambda at: -mine[at][1]):
        _, a, b = mine[at]
        text = text[:a] + new[now[at][1]:now[at][2]] + text[b:]
    if _says(text) != {at: moved[at][1] if at in moved else v[0] for at, v in mine.items()}:
        raise ValueError("the newer values do not fit in this file")
    head = _head(base)
    if head and _head(text) == head:
        text = _head(new) + text[len(head):]
    return text, moved


def _shipped_before(text: str | None) -> bool:
    return text is not None and hashlib.sha256(text.encode("utf-8")).hexdigest()[:16] in BEFORE


def _base_of(name: str, house: str) -> str | None:
    """The text Morph last put in this file: the one kept beside it, or, in a
    house from before one was, the newest one in the file's own history that
    Morph is known to have shipped."""
    kept = _read(paths.THEMES_DIR / BASE / name)
    if kept is not None:
        return kept
    rel = f"themes/{name}"
    if _shipped_before(house):
        return house
    return next((text for c in gitrepo.log(500, rel) if _shipped_before(text := gitrepo.file_at(c["sha"], rel))), None)


def _kept(house: str, base: str, new: str) -> list[tuple]:
    """The places where this house has a value of its own and Morph a newer one."""
    was, now = _says(base), _says(new)
    return [at for at, value in _says(house).items()
            if at in was and at in now and was[at] != now[at] and value not in (was[at], now[at])]


def _words(variable: str) -> str:
    return variable.removeprefix("morph-").removesuffix("-color").replace("-", " ")


def _list(words) -> str:
    words = list(dict.fromkeys(words))
    return " and ".join([", ".join(words[:-1]), words[-1]] if len(words) > 1 else words)


def refresh() -> str:
    """Bring this house's theme files up to this release, where they are
    still Morph's: the commit, or "" when no value moved. A file that does
    not read, or whose base nobody knows, is left as it is."""
    here = paths.THEMES_DIR
    moved: dict[str, dict] = {}
    kept: list[tuple] = []
    done = []
    for src in _ours():
        name, new = src.name, _read(src)
        house = _read(here / name)
        if house is None or new is None or _read(here / BASE / name) == new:
            continue
        base = _base_of(name, house)
        try:
            text, changes = merge(house, base, new) if base is not None else (house, {})
        except (ValueError, yaml.YAMLError) as exc:
            log.info("themes/%s was left as it is until it reads: %s", name, exc)
            continue
        if text != house:
            paths.write_text(here / name, text)
        if changes:
            moved[name] = changes
        kept += _kept(house, base, new) if base is not None else []
        done.append((name, new))
    sha = ""
    if moved:
        said = "Updated Morph's themes: " + _list(_words(at[-1]) for rows in moved.values() for at in rows)
        if kept:
            said += f" (kept your own {_list(f'{_words(at[-1])} in {at[0]}' for at in kept)})"
        lines = [f"{' '.join(at)}: {was} to {now}" for rows in moved.values() for at, (was, now) in rows.items()]
        sha = gitrepo.commit(said + "\n\n" + "\n".join(lines), "morph")
    for name, new in done:
        paths.write_text(here / BASE / name, new)
    return sha


def install() -> None:
    """Put in each file this house never had, once: one a later release adds
    arrives in a house that already has the folder, and one it deleted on
    purpose is never put back."""
    here = paths.THEMES_DIR
    if not _ours():
        return
    here.mkdir(parents=True, exist_ok=True)
    said = _read(here / SHIPPED)
    # A folder from before the record: what is in it was shipped.
    shipped = {f.name for f in here.glob("*.yaml")} if said is None else set(said.split())
    for src in _ours():
        text = _read(src)
        if src.name not in shipped and not (here / src.name).exists() and text is not None:
            paths.write_text(here / BASE / src.name, text)
            paths.write_text(here / src.name, text)
        shipped.add(src.name)
    try:
        paths.write_text(here / SHIPPED, "\n".join(sorted(shipped)) + "\n")
    except OSError:
        pass  # unrecorded: the next start asks again, and a file still there is never copied over
