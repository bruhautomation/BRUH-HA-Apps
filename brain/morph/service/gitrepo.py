"""The dashboard's history: /config/morph is a git repository.

Every change is one commit, whoever made it — Edit, brAIn, an approved
suggestion, or somebody with a text editor — and Undo is a revert of that
commit. This is the reason Morph has a service in brAIn's container at all:
Home Assistant's own container does not promise a ``git`` binary, and the files
brAIn edits have to have a history brAIn's edits cannot skip.

Only this service runs ``git`` here. brAIn edits the files and leaves the
committing to Morph, which is told what each change was for (the request
that caused it) so the log reads as what happened rather than as "edit".

Three rules:

* **A change nobody announced is still committed** (`commit_pending`), as
  "<what it touched> edited outside Morph", so a revert never takes
  somebody's hand edit with the next one.
* **Undo is a revert, never a reset.** Reset rewrites history; a revert is
  itself a commit, so undoing an undo is possible and the log stays the
  record of what the dashboard went through.
* **A commit's author says which face made it** (``person``, ``brain``,
  ``learning``, ``outside``), which is what the learning loop reads to tell
  a change brAIn made that a person then undid from one a person made.
"""
from __future__ import annotations

import os
import re
import subprocess
import threading
import time

import morphcode
import paths

AUTHORS = {
    "person": "Morph Edit <edit@morph.local>",
    "brain": "brAIn <brain@morph.local>",
    "learning": "Morph learning <learning@morph.local>",
    "outside": "Outside Morph <outside@morph.local>",
    "morph": "Morph <morph@morph.local>",
}

# git refuses two writers at once (index.lock) and a tell's commit, a save
# and the watcher run in different threads, so every mutation takes this.
_LOCK = threading.RLock()

GITIGNORE = "# Morph's own scratch files\n.morph-*\n*.tmp\n"


# The commands that change the repository (all run under _LOCK), and how old
# a lock file has to be before one of them takes it for a dead git's.
_WRITES = ("add", "commit", "revert", "checkout", "reset", "rm")
_LOCK_STALE_S = 60
_unlocked = False


class GitError(RuntimeError):
    """A git command that failed, as a sentence somebody can read."""


def _clear_stale_locks() -> None:
    """Remove what a git that was killed left behind (a power cut, an update
    in the middle of a commit, a command stopped at its timeout): git then
    refuses every later change until the file is deleted by hand. Only this
    service writes here, so a lock found at its first write is nobody's, and
    later one is once no command of ours could still be running."""
    global _unlocked
    git = paths.MORPH_DIR / ".git"
    for f in [git / "index.lock", git / "HEAD.lock", *git.glob("refs/heads/*.lock")]:
        try:
            if not _unlocked or time.time() - f.stat().st_mtime > _LOCK_STALE_S:
                f.unlink()
        except OSError:
            pass  # no lock, which is the ordinary case
    _unlocked = True


def _git(*args: str, check: bool = True, timeout: int = 30) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.update({"GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"})
    if args[0] in _WRITES:
        _clear_stale_locks()
    r = subprocess.run(
        ["git", "-c", "safe.directory=*", "-c", "core.quotepath=off", *args],
        cwd=str(paths.MORPH_DIR), capture_output=True, encoding="utf-8",
        errors="replace", timeout=timeout, env=env)
    if check and r.returncode:
        if "No space left" in r.stderr:
            raise GitError("the disk is full, so the change is not in the dashboard's history")
        said = next((ln for ln in r.stderr.splitlines() if ln.strip()), f"exit {r.returncode}")
        raise GitError(f"the dashboard's history could not be written ({said[:200]})")
    return r


def ensure() -> None:
    paths.MORPH_DIR.mkdir(parents=True, exist_ok=True)
    if not (paths.MORPH_DIR / ".git").is_dir():
        _git("init", "-q")
        _git("config", "user.name", "Morph")
        _git("config", "user.email", "morph@morph.local")
    ignore = paths.MORPH_DIR / ".gitignore"
    if not ignore.exists():
        ignore.write_text(GITIGNORE, encoding="utf-8")


_SHA = re.compile(r"[0-9a-f]{40}")


def head() -> str:
    """The newest commit's first 12 characters, "" before there is one. Read
    off the files git keeps it in: this is asked every few seconds for as
    long as the house stands, and a git process each time is work for
    nothing."""
    git = paths.MORPH_DIR / ".git"
    try:
        at = (git / "HEAD").read_text(encoding="utf-8").strip()
        if at.startswith("ref: "):
            ref = at[5:]
            try:
                at = (git / ref).read_text(encoding="utf-8").strip()
            except FileNotFoundError:
                packed = (git / "packed-refs").read_text(encoding="utf-8")
                at = next((ln[:40] for ln in packed.splitlines() if ln[41:] == ref), "")
        if _SHA.fullmatch(at):
            return at[:12]
    except (OSError, UnicodeDecodeError):
        pass  # not written yet, or kept some other way: git knows
    r = _git("rev-parse", "--short=12", "HEAD", check=False)
    return r.stdout.strip() if r.returncode == 0 else ""


def pending() -> list[str]:
    """Every file changed since the last commit."""
    out, rows = [], iter(_git("status", "--porcelain", "-z", "-uall", check=False).stdout.split("\0"))
    for row in rows:
        if len(row) > 3:
            out.append(row[3:])
            if "R" in row[:2] or "C" in row[:2]:
                next(rows, "")  # the name it had before
    return out


# What a person calls a file here, by the folder it is in.
_FOLDERS = {"cards": "Card", "types": "Card type", "dashboards": "Dashboard", "themes": "Theme",
            "frontend": "Morph's own", "archive": "Archived dashboard"}
_FILES = {"dashboard.yaml": "Dashboard", "LEARNED.md": "Lessons", "AGENTS.md": "Guide"}
NAMED = 3


def name_of(path: str) -> str:
    """One file of /config/morph in words: "Dashboard", "Card doors"."""
    folder, _, name = path.partition("/")
    if not name or folder not in _FOLDERS:
        return _FILES.get(path, path)
    return f"{_FOLDERS[folder]} {name if folder == 'frontend' else name.rsplit('.', 1)[0]}"


def names_of(files: list[str]) -> str:
    """The files of one change in words, a long list cut to a count."""
    # What Morph keeps beside a file for itself (its base, a list) goes with it.
    seen = list(dict.fromkeys(name_of(f) for f in files if "/." not in f)) or ["A file"]
    said, more = seen[:NAMED], len(seen) - NAMED
    if more > 0:
        said.append(f"{more} more")
    return " and ".join([", ".join(said[:-1]), said[-1]] if len(said) > 1 else said)


def commit(message: str, who: str = "morph") -> str:
    with _LOCK:
        return _commit_locked(message, who)


def _commit_locked(message: str, who: str = "morph") -> str:
    """Commit everything that changed. Returns the new head, or "" when
    there was nothing to commit — which is an answer, not a failure."""
    ensure()
    # A change to Morph's own code is committed with the record of which
    # Morph it was written against (morphcode.py), so Undo puts both back.
    try:
        morphcode.record_bases()
    except Exception:  # noqa: BLE001 — a record is a convenience; the commit is not
        pass
    _git("add", "-A")
    if not _git("diff", "--cached", "--quiet", check=False).returncode:
        return ""
    _git("commit", "-q", "--author", AUTHORS.get(who, AUTHORS["morph"]),
         "-m", (message or "Changed the dashboard").strip()[:2000])
    _give_back()
    return head()


def commit_pending() -> str:
    with _LOCK:
        return _commit_pending_locked()


def _commit_pending_locked() -> str:
    files = pending()
    return commit(f"{names_of(files)} edited outside Morph", "outside") if files else ""


def _give_back() -> None:
    """Everything outside .git goes to brAIn's uid, so its next edit is an
    in-place write it is allowed to make."""
    if os.geteuid() != 0:
        return
    for root, dirs, files in os.walk(paths.MORPH_DIR):
        if ".git" in dirs:
            dirs.remove(".git")
        for name in dirs + files:
            full = os.path.join(root, name)
            try:
                if not os.path.islink(full):
                    os.chown(full, paths.BRAIN_UID, paths.BRAIN_UID)
            except OSError:
                pass  # ownership is a convenience; brAIn's edit hook hands a file back anyway


def revert(sha: str, message: str = "") -> tuple[bool, str]:
    with _LOCK:
        return _revert_locked(sha, message)


NOTHING_LEFT = "Nothing of that change is left to undo: it was undone already, or a later change replaced it."


def _revert_locked(sha: str, message: str = "") -> tuple[bool, str]:
    """Revert one commit. Refuses a sha that is not a commit in this
    repository, and backs out cleanly when the revert conflicts with what
    came after (the person is told which, rather than left with a file full
    of conflict markers that the dashboard cannot read)."""
    if not sha or not all(c in "0123456789abcdef" for c in sha.lower()) or len(sha) > 40:
        return False, "That is not a version of this dashboard."
    if _git("cat-file", "-e", f"{sha}^{{commit}}", check=False).returncode:
        return False, "That version is not in this dashboard's history."
    commit_pending()
    r = _git("revert", "--no-edit", "--no-commit", sha, check=False)
    if r.returncode:
        _git("revert", "--abort", check=False)
        _git("reset", "-q", "--hard", "HEAD", check=False)
        return False, ("A later change touched the same lines, so this one cannot be undone on "
                       + "its own. Restore an earlier version from brAIn's ⚙ › Dashboard › History.")
    subject = _git("log", "-1", "--format=%s", sha, check=False).stdout.strip()
    full = _git("rev-parse", sha, check=False).stdout.strip()
    new = commit(f"{message or 'Undid: ' + subject}\n\nThis reverts commit {full}.", "person")
    return (True, new) if new else (False, NOTHING_LEFT)


def restore(sha: str) -> tuple[bool, str]:
    with _LOCK:
        return _restore_locked(sha)


# What a version of the dashboard is made of. The rest of the folder is not
# taken back with it: LEARNED.md is what the household said since, a Home
# Assistant dashboard has a Restore of its own (`restore_path`), and AGENTS.md
# is this release's.
VERSIONED = ("dashboard.yaml", "cards", "types", "frontend")


def _restore_locked(sha: str) -> tuple[bool, str]:
    """Put the dashboard back as it was at one version — as a NEW commit,
    so restoring is itself undoable. A copy of Morph's code made since goes
    (it runs in place of Morph's own whatever dashboard.yaml says); a card
    file or card type made since stays, because the old dashboard does not
    use it and another dashboard, or another app, may."""
    if not sha or not all(c in "0123456789abcdef" for c in sha.lower()) or len(sha) > 40:
        return False, "That is not a version of this dashboard."
    if _git("cat-file", "-e", f"{sha}^{{commit}}", check=False).returncode:
        return False, "That version is not in this dashboard's history."
    commit_pending()
    then = _git("ls-tree", "-r", "-z", "--name-only", sha, "--", *VERSIONED).stdout.split("\0")
    back = [p for p in VERSIONED if any(f == p or f.startswith(p + "/") for f in then)]
    if "dashboard.yaml" not in back:
        return False, "There was no dashboard yet in that version."
    since = [f for f in _git("ls-files", "-z", "--", "frontend").stdout.split("\0") if f and f not in then]
    if since:
        _git("rm", "-q", "--", *since)
    _git("checkout", sha, "--", *back)
    subject = _git("log", "-1", "--format=%s", sha, check=False).stdout.strip()
    full = _git("rev-parse", sha, check=False).stdout.strip()
    # The version it went back to, in the body, the way a revert names its
    # commit: `is_restored_over` reads it so a change a person restored
    # away counts as one they did not keep.
    new = commit(f"Restored the version from “{subject}”\n\nThis restores commit {full}.", "person")
    return (True, new) if new else (False, "The dashboard is that version already.")


def restore_path(sha: str, path: str, label: str = "") -> tuple[bool, str]:
    """Put ONE file back as it was at a version (a Home Assistant dashboard's
    YAML), as a new commit; everything else stays as it is now."""
    with _LOCK:
        if not sha or not all(c in "0123456789abcdef" for c in sha.lower()) or len(sha) > 40:
            return False, "That is not a version of this dashboard."
        if _git("cat-file", "-e", f"{sha}:{path}", check=False).returncode:
            return False, "That version is not in this dashboard's history."
        _commit_pending_locked()
        _git("checkout", sha, "--", path)
        subject = _git("log", "-1", "--format=%s", sha, check=False).stdout.strip()
        new = _commit_locked(f"Restored {label or path} to the version from “{subject}”", "person")
        return (True, new) if new else (False, "It is that version already.")


def merged(mine, base, theirs) -> str | None:
    """One file's two changes brought together: ``base`` as both ``mine`` and
    ``theirs`` changed it. None when they changed the same place, or cannot
    be read as text; nothing is written either way."""
    r = _git("merge-file", "-p", str(mine), str(base), str(theirs), check=False)
    return r.stdout if r.returncode == 0 else None


def log(limit: int = 60, path: str = "") -> list[dict]:
    """The newest commits (only those touching ``path`` when given)."""
    args = ["log", f"-{max(1, min(500, limit))}", "--abbrev=12", "--format=%h%x1f%an%x1f%at%x1f%s"]
    if path:
        args += ["--", path]
    r = _git(*args, check=False)
    out = []
    for line in r.stdout.splitlines():
        parts = line.split("\x1f")
        if len(parts) != 4:
            continue
        who = next((k for k, v in AUTHORS.items() if v.split(" <")[0] == parts[1]), "outside")
        out.append({"sha": parts[0], "who": who, "at": int(parts[2] or 0), "message": parts[3]})
    return out


def changed_files(sha: str) -> list[str]:
    r = _git("show", "--name-only", "--format=", sha, check=False)
    return [x for x in r.stdout.splitlines() if x.strip()]


def diff(sha: str, prefix: str = "", limit: int = 12000, exclude: str = "") -> str:
    """What one commit changed, as a patch (under ``prefix`` only when
    given, and never under ``exclude``), cut at ``limit`` characters with a
    line saying so."""
    args = ["show", "--format=", "--no-color", sha]
    if prefix or exclude:
        args += ["--", prefix or "."]
        if exclude:
            args.append(f":(exclude){exclude}")
    out = _git(*args, check=False).stdout
    return out if len(out) <= limit else out[:limit] + f"\n… (cut: {len(out) - limit} more characters)\n"


def file_at(sha: str, path: str) -> str | None:
    """A file's text as it was at ``sha``; None when it did not exist then
    (or there is no such commit), which is a different answer from empty."""
    if not sha:
        return None
    r = _git("show", f"{sha}:{path}", check=False)
    return r.stdout if r.returncode == 0 else None


_UNDID = re.compile(r"This (reverts|restores) commit ([0-9a-f]{40})")
# (the newest commit it was read at, what it read)
_answers: tuple[str, tuple] = ("", ({}, set(), []))


def _undoings() -> tuple[dict, set, list]:
    """What the whole history says was taken back, in one git command and
    read again only once there is a new commit: where each commit stands
    (0 is the newest), every commit a later one reverts, and each Restore
    as (where it stands, where the version it went back to stands)."""
    global _answers
    now = head()
    if not now or now == _answers[0]:
        return _answers[1]
    at: dict[str, int] = {}
    reverted: set[str] = set()
    back: list[tuple[int, str]] = []
    r = _git("log", "--format=%H%x1f%b%x1e", check=False)
    for row in r.stdout.split("\x1e"):
        sha, _, body = row.strip().partition("\x1f")
        if not sha:
            continue
        at[sha] = len(at)
        for how, other in _UNDID.findall(body):
            if how == "reverts":
                reverted.add(other)
            else:
                back.append((at[sha], other))
    found = (at, reverted, [(i, at[other]) for i, other in back if other in at])
    if r.returncode == 0:
        _answers = (now, found)
    return found


def _full(sha: str, known) -> str:
    """The commit a shortened name stands for among ``known``, or ""."""
    if len(sha) < 7:
        return ""
    return sha if sha in known else next((k for k in known if k.startswith(sha)), "")


def is_restored_over(sha: str) -> bool:
    """Whether a later Restore went back to a version from before this
    commit — the dashboard put back as it was, which undoes this change as
    surely as a revert does (`restore` names the version in its body)."""
    at, _, restores = _undoings()
    here = at.get(_full(sha, at)) if restores else None
    return here is not None and any(later < here < version for later, version in restores)


def is_reverted(sha: str) -> bool:
    """Whether a later commit undid this one — the signal the learning loop
    reads as "a person did not keep this"."""
    return bool(_full(sha, _undoings()[1]))
