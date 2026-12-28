#!/usr/bin/env python3
"""Every check a change has to pass, in one command and a few seconds.

    python3 .github/scripts/check.py                    # what CI runs
    python3 .github/scripts/check.py --base origin/main # plus the version bump

It answers one question: would this change break an install? In order:

  lint      ruff over every Python file (a syntax error or an undefined name)
  syntax    `node --check` on the panels' JavaScript, `bash -n` on the scripts
  manifests every add-on's YAML and JSON parses; config.yaml, the
            integration's manifest and the changelog agree on the version
  bump      (with --base) an add-on whose files changed has a new version,
            or Home Assistant never offers the update
  docs      brAIn's in-panel guide (panel/docs.js) is the one its DOCS.md
            builds
  ui        the shared UI token block matches branding/ui/tokens.css, and no
            stylesheet uses more distinct spacing, radius, font-size or
            media-query values than .github/scripts/ui_baseline.json allows
  sizes     no source file passes 2,000 lines, and the ones that already had
            are listed in size_baseline.json with a ceiling that only falls
  tests     the small suite in tests/: the action gate, protected entities,
            the tripwire, house rules, camera policy, service gates,
            redaction, add-on download hashes, the devloop's own gates

There is deliberately nothing slow here. A check that takes minutes is run
less often than one that takes seconds, and this is the only gate there is.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
# Built by their own toolchains (TypeScript, bundlers), not loadable as-is.
NOT_PLAIN_JS = ("bruh-garden/app/", "bruh-cooking/frontend/")
NOT_SHIPPED = ("CHANGELOG.md", "README.md", "DOCS.md")
problems: list[str] = []


def run(*argv: str) -> subprocess.CompletedProcess:
    return subprocess.run(argv, cwd=ROOT, capture_output=True, text=True)


def tracked(*patterns: str) -> list[str]:
    return run("git", "ls-files", *patterns).stdout.split("\n")[:-1]


def step(name: str, fn) -> None:
    before, started = len(problems), time.monotonic()
    fn()
    mark = "ok  " if len(problems) == before else "FAIL"
    print(f"{mark} {name:<10} {time.monotonic() - started:5.1f}s", flush=True)


def lint() -> None:
    done = run("ruff", "check", ".", "--quiet")
    if done.returncode:
        problems.append("ruff:\n" + (done.stdout + done.stderr).strip())


def _syntax_of(path: str) -> str | None:
    if path.endswith((".js", ".mjs")):
        done = run("node", "--check", path)
    else:
        done = run("bash", "-n", path)
    return None if done.returncode == 0 else f"{path}: {done.stderr.strip()[-400:]}"


def syntax() -> None:
    files = [p for p in tracked("*.js", "*.mjs")
             if not p.startswith(NOT_PLAIN_JS) and not p.endswith(".min.js")]
    for path in tracked():
        if path.endswith((".js", ".mjs", ".py", ".md", ".json", ".yaml")):
            continue
        try:
            with open(ROOT / path, "rb") as fh:
                first = fh.readline(120)
        except OSError:
            continue
        if first.startswith(b"#!") and (b"bash" in first or first.strip() == b"#!/bin/sh"):
            files.append(path)
    with ThreadPoolExecutor(8) as pool:
        problems.extend(p for p in pool.map(_syntax_of, files) if p)


def _version(config: Path) -> str:
    match = re.search(r'^version:\s*"?([^"\s]+)"?', config.read_text(), re.M)
    return match.group(1) if match else ""


def addons() -> list[Path]:
    return sorted(p.parent for p in ROOT.glob("*/config.yaml"))


def manifests() -> None:
    import yaml
    for path in tracked("*/config.yaml", "*/build.yaml", "*/translations/*.yaml",
                        "repository.yaml", "*/custom_components/*/services.yaml"):
        try:
            yaml.safe_load((ROOT / path).read_text())
        except yaml.YAMLError as exc:
            problems.append(f"{path}: not valid YAML: {exc}")
    for path in tracked("*/custom_components/*/*.json",
                        "*/custom_components/*/translations/*.json"):
        try:
            json.loads((ROOT / path).read_text())
        except ValueError as exc:
            problems.append(f"{path}: not valid JSON: {exc}")
    for addon in addons():
        version = _version(addon / "config.yaml")
        if not version:
            problems.append(f"{addon.name}/config.yaml: no version")
            continue
        for manifest in addon.glob("custom_components/*/manifest.json"):
            theirs = json.loads(manifest.read_text()).get("version")
            if theirs != version:
                problems.append(f"{addon.name}: config.yaml is {version} but "
                                f"{manifest.relative_to(ROOT)} is {theirs}")
        changelog = addon / "CHANGELOG.md"
        if changelog.exists():
            top = re.search(r"^##\s+\[?v?(\d+\.\d+\.\d+)", changelog.read_text(), re.M)
            if not top or top.group(1) != version:
                problems.append(f"{addon.name}: config.yaml is {version} but the "
                                f"changelog's newest entry is "
                                f"{top.group(1) if top else 'missing'}")


def bump(base: str) -> None:
    for addon in addons():
        changed = [p for p in run("git", "diff", "--name-only", f"{base}...HEAD",
                                  "--", f"{addon.name}/").stdout.split()
                   if Path(p).name not in NOT_SHIPPED]
        if not changed:
            continue
        before = run("git", "show", f"{base}:{addon.name}/config.yaml")
        match = re.search(r'^version:\s*"?([^"\s]+)"?', before.stdout, re.M)
        if match and match.group(1) == _version(addon / "config.yaml"):
            problems.append(f"{addon.name}: {len(changed)} file(s) changed "
                            f"({changed[0]} …) but the version is still "
                            f"{match.group(1)}; bump config.yaml, the manifest "
                            "and the changelog")


def docs() -> None:
    done = run(sys.executable, "brain/panel/build-docs.py", "--check")
    if done.returncode:
        problems.append("brain/panel/docs.js is not what brain/DOCS.md builds; run "
                        "python3 brain/panel/build-docs.py\n"
                        + (done.stdout + done.stderr).strip()[-600:])


SIZE_LIMIT = 2000
SIZE_FILE = ROOT / ".github/scripts/size_baseline.json"
# Built from something else, or somebody else's layout.
NOT_WRITTEN_HERE = ("bruh-garden/app/", "bruh-cooking/", "docs/", "tests/", "brain/panel/docs.js")


def _sizes() -> dict[str, int]:
    found = {}
    for path in tracked("*.py", "*.js", "*.mjs", "*.css", "*.html", "*.sh"):
        if path.startswith(NOT_WRITTEN_HERE) or not (ROOT / path).is_file():
            continue
        lines = (ROOT / path).read_bytes().count(b"\n")
        if lines > SIZE_LIMIT:
            found[path] = lines
    return found


def sizes() -> None:
    ceilings = json.loads(SIZE_FILE.read_text())
    now = _sizes()
    for path, lines in now.items():
        top = ceilings.get(path, SIZE_LIMIT)
        if lines > top:
            problems.append(
                f"{path} is {lines} lines and its ceiling is {top}. Move a part of it "
                "into a file of its own (brain/panel/areas/ is how the panel's server "
                "did it) rather than raise the number")
    # A file that shrank keeps its new size: the ceiling follows it down.
    if any(now.get(p, 0) + 100 < top for p, top in ceilings.items()):
        print("sizes: a big file shrank; lock it in with "
              "`python3 .github/scripts/check.py --lower-sizes`", flush=True)


def lower_sizes() -> None:
    """Every ceiling down to the next hundred above the file, never up."""
    old = json.loads(SIZE_FILE.read_text()) if SIZE_FILE.exists() else None
    new = {}
    for path, lines in sorted(_sizes().items()):
        top = -(-lines // 100) * 100
        new[path] = top if old is None else min(top, old.get(path, SIZE_LIMIT))
    SIZE_FILE.write_text(json.dumps(new, indent=1) + "\n")


def tests() -> None:
    done = run(sys.executable, "-m", "pytest")
    if done.returncode:
        problems.append("pytest:\n" + done.stdout[-6000:] + done.stderr[-2000:])


def ui() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import ui_ratchet
    found, hints = ui_ratchet.check()
    problems.extend(found)
    for hint in hints:
        print(hint, flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", help="also require a version bump against this ref")
    ap.add_argument("--lower-sizes", action="store_true",
                    help="lower size_baseline.json to what the files are now")
    args = ap.parse_args()
    if args.lower_sizes:
        lower_sizes()
        return 0
    started = time.monotonic()
    step("lint", lint)
    step("syntax", syntax)
    step("manifests", manifests)
    if args.base:
        step("bump", lambda: bump(args.base))
    step("docs", docs)
    step("ui", ui)
    step("sizes", sizes)
    step("tests", tests)
    print(f"{'FAILED' if problems else 'passed'} in {time.monotonic() - started:.1f}s")
    for problem in problems:
        print("\n" + problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
