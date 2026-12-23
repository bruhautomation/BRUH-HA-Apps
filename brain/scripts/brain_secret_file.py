"""A secret two containers share through `/config/.brain`: the token Home
Assistant (root) hands the voice pool, and the one it hands the connector's
bridge. Both processes run as root and make their own.

That folder belongs to the `claude` user, which every brAIn run executes as,
so what is found there is not taken on trust: the secret counts only in a
plain file of this process's own user that nobody else may open. Anything
else (a file handed to that user by an older version, a copy a session put
there, a link) is replaced by a new secret, which Home Assistant reads at its
next request.

Stdlib only.
"""
from __future__ import annotations

import os
import secrets
import stat
import tempfile


def _held(path: str) -> str:
    """The secret in `path`, or "" where another user may know it."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, encoding="utf-8") as fh:
        st = os.fstat(fh.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() \
                or st.st_mode & 0o077 or st.st_nlink != 1:
            return ""
        return fh.read().strip()


def load_or_create(path: str, size: int) -> str:
    """The secret in `path`, or a new one of `size` random bytes, 0600."""
    try:
        held = _held(path)
    except (OSError, ValueError):
        held = ""
    if len(held) >= size:
        return held
    fresh = secrets.token_hex(size)
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    # Made under a name of its own (0600 from the start) and renamed over:
    # a file or a link waiting at `path` is never written through.
    fd, made = tempfile.mkstemp(dir=folder, prefix=".secret-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(fresh)
        os.replace(made, path)
    except OSError:
        os.unlink(made)
        raise
    return fresh
