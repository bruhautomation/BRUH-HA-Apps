#!/usr/bin/env python3
"""note-check.py <jar> <updated|current|kept|failed> [why]

Writes down what looking for a newer build of a plugin or mod came to, so the
panel can say it on that jar's row. The installers (install-plugin.sh,
popular-plugins.sh, install-bedrock-support.sh) call it where they know the
answer: a jar's own date is the day its build was published, which says nothing
about when somebody last looked.

`.bruh-checks.json` in the server folder: {jar: {checked_at, result, why}}.
A jar that is gone takes its line with it.
"""
import json
import os
import sys
import time
from pathlib import Path

RESULTS = ("updated", "current", "kept", "failed")


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 4) or argv[2] not in RESULTS or "/" in argv[1]:
        print(__doc__, file=sys.stderr)
        return 2
    server = Path(os.environ.get("MC_SERVER_DIR", "/config/minecraft"))
    path = server / ".bruh-checks.json"
    try:
        checks = json.loads(path.read_text())
    except (OSError, ValueError):
        checks = {}
    if not isinstance(checks, dict):
        checks = {}
    checks[argv[1]] = {"checked_at": int(time.time()), "result": argv[2],
                       "why": argv[3] if len(argv) > 3 else ""}
    there = {jar: row for jar, row in checks.items()
             if any((server / folder / jar).is_file() for folder in ("plugins", "mods"))}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(there, indent=2, sort_keys=True))
    tmp.replace(path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
