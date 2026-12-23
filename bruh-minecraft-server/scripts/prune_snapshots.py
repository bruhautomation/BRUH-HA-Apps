#!/usr/bin/env python3
"""Thin the world backup repository's history, the older the thinner.

    prune_snapshots.py --repo DIR --keep N [--dry-run]

Which snapshots stay is `panel/snapshots.prune_plan`: the newest N, everything
of the last two days, the newest of each day for 30 days and of each week
before that (in the house's time zone), every manual one, and for 90 days
every one taken before a restore or a world change.

How it changes history, and why it is safe (#2002: the old prune moved
`refs/heads/main` to the very first snapshot, and did nothing on `master`):

* It works on whatever branch HEAD names, and does nothing on a detached
  HEAD or a history that is not one straight line.
* The kept snapshots are written again, oldest first, as new commits with
  their own trees, messages and dates, onto a new ref
  (`refs/bruh-minecraft/pruned`); a dropped snapshot's changes are simply
  in the next kept one, because every snapshot is the whole world.
* The branch moves only when the new newest commit's tree is identical to
  the old one's, and only if the branch has not moved meanwhile.
* The old branch tip is kept as `refs/bruh-minecraft/before-prune` until
  the next run, and git's reflog keeps it too, for a day. Every run that
  drops over `BIG` snapshots also keeps its own for a week, under
  `refs/bruh-minecraft/before-big-prune/`: the first run after an update, a
  much lower keep count or a clock that was wrong takes out what a person
  could still restore the day before. The week is counted from run to run, a
  day at most at a time (`age_copies`), so a wrong clock cannot end it early.
  Nothing is garbage collected here: tidy-backups.sh does that, and leaves
  what any of them names.
* The working tree and the index are never touched: the tree HEAD names is
  the same before and after.

`--dry-run` prints every snapshot as kept (and why) or dropped, and changes
nothing.
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

PRUNED_REF = "refs/bruh-minecraft/pruned"
BACKUP_REF = "refs/bruh-minecraft/before-prune"
WEEK_REF = "refs/bruh-minecraft/before-big-prune"
BIG = 48                 # more dropped at once than an ordinary run ever does
WEEK_S = 7 * 86400
AGES = "bruh-minecraft-copies.json"    # in the .git folder: how old each copy is


def _load_snapshots():
    # scripts/ and panel/ sit side by side in the repository and in the image.
    path = Path(__file__).resolve().parent.parent / "panel" / "snapshots.py"
    spec = importlib.util.spec_from_file_location("bruh_mc_snapshots", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


snapshots = _load_snapshots()


class Refused(Exception):
    """Pruning stops here and history stays exactly as it was."""


def git(repo: str, *args: str, stdin: str | None = None,
        env: dict | None = None, check: bool = True) -> str:
    proc = subprocess.run(["git", "-C", repo, *args], input=stdin, text=True,
                          capture_output=True, env={**os.environ, **(env or {})})
    if check and proc.returncode != 0:
        raise Refused(f"git {args[0]} failed: {proc.stderr.strip()[:300]}")
    return proc.stdout


FIELDS = ("sha", "tree", "parents", "an", "ae", "ad", "cn", "ce", "cd", "ct", "body", "msg")


def read_history(repo: str, tip: str) -> list[dict]:
    out = git(repo, "log", "--first-parent", "--date=raw",
              "--format=%x1e%H%x1f%T%x1f%P%x1f%an%x1f%ae%x1f%ad%x1f%cn%x1f%ce%x1f%cd%x1f%ct%x1f%b%x1f%B",
              tip)
    commits = []
    for rec in out.split("\x1e")[1:]:
        parts = rec.split("\x1f")
        if len(parts) != len(FIELDS):
            raise Refused("a snapshot's message could not be read")
        c = dict(zip(FIELDS, parts))
        c["msg"] = c["msg"].rstrip("\n") + "\n"
        c["kind"], c["players"] = snapshots.record(c["body"])
        c["ts"] = int(c["ct"])
        commits.append(c)
    return commits


def plan(repo: str, keep: int) -> tuple[str, str, list[dict], list[str | None]]:
    branch = git(repo, "symbolic-ref", "-q", "HEAD", check=False).strip()
    if not branch.startswith("refs/heads/"):
        raise Refused("HEAD is not on a branch")
    tip = git(repo, "rev-parse", "--verify", "-q", branch + "^{commit}").strip()
    if git(repo, "rev-list", "--min-parents=2", "--count", tip).strip() != "0":
        raise Refused("the history is not one straight line")
    commits = read_history(repo, tip)
    if any(len(c["parents"].split()) > 1 for c in commits):
        raise Refused("the history is not one straight line")
    return branch, tip, commits, snapshots.prune_plan(commits, keep)


def show(commits: list[dict], why: list[str | None], branch: str) -> None:
    dropped = sum(1 for w in why if w is None)
    print(f"{branch}: {len(commits)} snapshots, {len(commits) - dropped} kept, {dropped} dropped")
    for c, w in zip(commits, why):
        when = dt.datetime.fromtimestamp(c["ts"], dt.timezone.utc).strftime("%Y-%m-%d %H:%M")
        who = "?" if c["players"] is None else str(c["players"])
        state = f"keep ({w})" if w else "drop"
        print(f"  {c['sha'][:10]}  {when}  {c['kind'] or '-':<22} players={who:<3} {state}")


def age_copies(repo: str) -> None:
    """Let go of the week-long copies that have had their week.

    Each run adds the time since the last one to every copy's age, never less
    than nothing and never more than a day. A clock that jumps costs a copy a
    day of its week at most, and a house that backs up rarely keeps it longer."""
    refs = git(repo, "for-each-ref", "--format=%(refname)", WEEK_REF, check=False).split()
    book = Path(git(repo, "rev-parse", "--absolute-git-dir").strip()) / AGES
    now = int(time.time())
    try:
        old = json.loads(book.read_text())
        step = max(0, min(86400, now - int(old["seen"])))
        ages = {str(k): int(v) + step for k, v in old["ages"].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        ages = {}       # nobody knows: every copy's week starts now
    kept = {ref: ages.get(ref, 0) for ref in refs if ages.get(ref, 0) < WEEK_S}
    for ref in refs:
        if ref not in kept:
            git(repo, "update-ref", "-d", ref, check=False)
    if not kept:
        book.unlink(missing_ok=True)
        return
    part = book.with_suffix(".part")
    part.write_text(json.dumps({"seen": now, "ages": kept}))
    part.replace(book)


def rewrite(repo: str, branch: str, tip: str, commits: list[dict],
            why: list[str | None]) -> str:
    oldest_first = list(zip(reversed(commits), reversed(why)))
    parent = ""
    changed = False
    for c, w in oldest_first:
        if w is None:
            changed = True
            continue
        if not changed:
            # Nothing older than this was dropped: the commit stays as it is.
            parent = c["sha"]
            continue
        env = {"GIT_AUTHOR_NAME": c["an"], "GIT_AUTHOR_EMAIL": c["ae"], "GIT_AUTHOR_DATE": c["ad"],
               "GIT_COMMITTER_NAME": c["cn"], "GIT_COMMITTER_EMAIL": c["ce"],
               "GIT_COMMITTER_DATE": c["cd"]}
        args = ["commit-tree", c["tree"]] + (["-p", parent] if parent else [])
        parent = git(repo, *args, stdin=c["msg"], env=env).strip()
    new_tip = parent
    if not new_tip:
        raise Refused("no snapshot would be left")
    git(repo, "update-ref", "-m", "bruh-minecraft: pruned snapshots", PRUNED_REF, new_tip)
    try:
        # The newest snapshot must be exactly the world it was.
        old_tree = git(repo, "rev-parse", tip + "^{tree}").strip()
        new_tree = git(repo, "rev-parse", new_tip + "^{tree}").strip()
        if old_tree != new_tree:
            raise Refused("the newest snapshot would not be the same world; nothing was changed")
        kept = sum(1 for w in why if w)
        if git(repo, "rev-list", "--count", new_tip).strip() != str(kept):
            raise Refused("the rewritten history does not hold every kept snapshot; nothing was changed")
        git(repo, "update-ref", "-m", "bruh-minecraft: before pruning", BACKUP_REF, tip)
        if len(commits) - kept > BIG:
            git(repo, "update-ref", f"{WEEK_REF}/{tip[:12]}", tip)
        # Compare-and-swap: refused if a snapshot landed on the branch meanwhile.
        git(repo, "update-ref", "-m", "bruh-minecraft: pruned old snapshots",
            branch, new_tip, tip)
    finally:
        git(repo, "update-ref", "-d", PRUNED_REF, check=False)
    return new_tip


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--repo", required=True)
    ap.add_argument("--keep", type=int, required=True)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    try:
        branch, tip, commits, why = plan(a.repo, a.keep)
        if a.dry_run:
            show(commits, why, branch)
            return 0
        # The previous run's backup has served its time: one run's worth.
        git(a.repo, "update-ref", "-d", BACKUP_REF, check=False)
        try:
            age_copies(a.repo)
        except OSError as e:
            print(f"Could not note how old the copies of the history are: {e}", file=sys.stderr)
        dropped = sum(1 for w in why if w is None)
        if not dropped:
            return 0
        rewrite(a.repo, branch, tip, commits, why)
        print(f"Pruned {dropped} old snapshot{'' if dropped == 1 else 's'} from {branch[len('refs/heads/'):]}; "
              f"kept {len(commits) - dropped}. The history before pruning is "
              + (f"{WEEK_REF}/{tip[:12]} for a week." if dropped > BIG else f"{BACKUP_REF} until the next prune."))
        return 0
    except Refused as e:
        print(f"Pruning skipped: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
