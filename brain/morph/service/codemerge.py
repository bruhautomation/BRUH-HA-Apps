"""An update under this house's changes to Morph's own code, brought together.

A copy in ``/config/morph/frontend`` is paused when a release changes the
module it was made from (``morphcode.py``). Most of the time the release and
the house changed different places, and then nobody has to be asked: Morph's
own file as it was when the copy was written is kept beside it, so the house's
change goes onto the new file by a plain three-way merge. That happens once,
as the update starts, in one commit History names and Undo takes back.

A copy is left exactly as it is, paused, when the two changed the same place,
when the result does not read as a module or does not fit the modules beside
it, when the original was not kept, or when somebody took its last merge back.
The note on the dashboard then offers brAIn's help, as it always did.
"""
from __future__ import annotations

import logging
import subprocess
import tempfile

import gitrepo
import morphcode
import paths

log = logging.getLogger("morph")

# What each copy was the last time it was brought onto a new file. Found that
# way again, somebody undid it, and it waits for them. Outside /config/morph,
# where Undo would take this back too.
DONE = paths.DATA / "code-merges.json"


def _was(name: str) -> str:
    """The copy and what it was made from."""
    code = morphcode.code_dir()
    return ":".join(morphcode._sha(p) for p in (code / name, code / morphcode.BASE_DIR / name))


def _reads(text: str) -> bool:
    """Whether JavaScript takes the text as a module. Two changes in
    different places can still each declare the same name."""
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".mjs", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            return subprocess.run(["node", "--check", f.name], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _merge(name: str) -> str | None:
    """The copy with this release's changes in it, or None."""
    mine, base = morphcode.code_dir() / name, morphcode.kept_base(name)
    try:
        mine.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    text = gitrepo.merged(mine, base, paths.SHIPPED / name) if base else None
    return text if text and _reads(text) else None


def _names(names: list[str]) -> str:
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def refresh(only: str = "", asked: bool = False) -> str:
    """Bring every copy this release's own file moved under (or the one
    named) onto that file: the commit, or "" when there was none to make.
    ``asked`` is a press, which makes again what somebody undid."""
    rows = morphcode.written()
    # `why` is a copy paused for something no merge answers.
    under = [r["name"] for r in rows if r["status"] == "paused" and not r.get("why") and only in ("", r["name"])]
    done = paths.read_json(DONE, {})
    done = done if isinstance(done, dict) else {}
    was = {n: _was(n) for n in under}
    texts = {n: _merge(n) for n in under if asked or done.get(n) != was[n]}
    texts = {n: text for n, text in texts.items() if text}
    # Taken together, because one of them may need what another brings.
    for name, why in morphcode.misfits(rows, texts).items() if texts else ():
        if texts.pop(name, None):
            log.info("frontend/%s stays paused: %s", name, "; ".join(why))
    kept, same = [], []
    for name, text in texts.items():
        if text == (paths.SHIPPED / name).read_text(encoding="utf-8"):
            # The release has the whole change, so there is nothing left of
            # the house's own to run in its place.
            morphcode.reset(name)
            same.append(name)
        else:
            paths.write_text(morphcode.code_dir() / name, text)
            morphcode.accept(name)
            kept.append(name)
    said = []
    if kept:
        said.append(f"Brought your change{'s' if len(kept) > 1 else ''} to Morph's {_names(kept)} onto the new version")
    if same:
        said.append(f"Morph's own {_names(same)} now {'have' if len(same) > 1 else 'has'} your change")
    if not said:
        return ""
    sha = gitrepo.commit(". ".join(said), "morph")
    paths.write_json(DONE, {**done, **{n: was[n] for n in texts}})
    return sha
