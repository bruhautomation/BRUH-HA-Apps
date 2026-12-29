"""Small JSON files in /data, written so a crash never leaves half of one.

Each write goes to a scratch file with a random name beside the target
(created exclusively, so two writers never share one), is flushed to disk,
then renamed over the target: a reader sees the old file or the new one.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading

_LOCK = threading.Lock()


def read_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return default
    except (OSError, ValueError):
        # A file that will not parse is kept aside, never silently replaced:
        # it is a person's screens.
        try:
            os.replace(path, path + ".unreadable")
        except OSError:
            pass
        return default
    return data if isinstance(data, type(default)) else default


def write_json(path: str, data, mode: int = 0o600) -> None:
    write_text(path, json.dumps(data, indent=1, sort_keys=True), mode)


def write_text(path: str, text: str, mode: int = 0o600) -> None:
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    with _LOCK:
        fd, scratch = tempfile.mkstemp(prefix=".tmp-", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(text)
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(scratch, mode)
            os.replace(scratch, path)
        except BaseException:
            try:
                os.unlink(scratch)
            except OSError:
                pass
            raise
