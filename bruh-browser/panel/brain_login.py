"""Claude Code's sign-in, borrowed from brAIn: sign in once, in brAIn.

This add-on's Claude Code needs a claude.ai ACCOUNT sign-in (an API key or a
setup-token keeps the Chrome integration off), and it used to need its own:
setup step 3, a terminal on the browser's screen and `/login`, even on a box
where brAIn was already signed in (owner: "I'm logged in to brAIn. Shouldn't
they be sharing sessions? … I only want to log in once").

Now brAIn lends its account sign-in (`brain/panel/sibling_login.py`,
`GET /api/sibling/claude-login` on brAIn's panel, answered only to this
add-on's own token). What arrives is the access token, its expiry, scopes
and plan: never the refresh token, which stays with brAIn, the only one that
renews. It is written to this add-on's own `~/.claude/.credentials.json`,
which is outside backups.

**A sign-in made here is never overwritten.** A credential file that carries
its own refresh token and is not the copy this module wrote is this add-on's
own sign-in (step 3's terminal): it is left alone and brAIn is not asked.

**Fresh before every errand** (`ensure`, from `before_run`): a borrowed token
cannot renew itself, so each errand asks brAIn for one that outlives the
errand's time limit, and brAIn renews its own first when it has to. Between
errands the page's timer asks (`peek`) only when there is no sign-in here or
the borrowed one is about to run out, at most once a minute, so the setup
step is right without an errand having run.

**When brAIn cannot lend** (it is signed in with a token or an API key, or
not at all) the reason is brAIn's own sentence, kept for the setup step,
and step 3's terminal still works as it always did.

Untested against a real CLI: whether Claude Code accepts a credential file
with no refresh token for `--chrome` for the life of the access token. If it
does not, the errand fails with setup step 3 and the terminal is the way.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import browser_atomic

log = logging.getLogger("bruh_browser.login")

BRAIN_PORT = int(os.environ.get("BROWSER_BRAIN_PORT", "8099"))
PEEK_EVERY_S = 60
SOON_S = 10 * 60             # a borrowed token with less than this left is asked for again
SPARE_S = 5 * 60             # how much longer than the errand the token should last


def _home() -> Path:
    return Path(os.environ.get("HOME", "/data/home"))


def credentials_path() -> Path:
    return _home() / ".claude" / ".credentials.json"


def note_path() -> Path:
    return _home() / ".claude" / ".brain_login.json"


def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _oauth() -> dict:
    data = _read(credentials_path())
    oauth = data.get("claudeAiOauth") if isinstance(data, dict) else None
    return oauth if isinstance(oauth, dict) else {}


def _mark(token: str) -> str:
    return hashlib.sha256(str(token).encode()).hexdigest()


def note() -> dict:
    data = _read(note_path())
    return data if isinstance(data, dict) else {}


def state(now: float | None = None) -> dict:
    """{"mode": "own" | "brain" | "none", "seconds_left", "error", "plan"}:
    whose sign-in Claude Code here has, read from the files."""
    now = time.time() if now is None else now
    oauth = _oauth()
    token = oauth.get("accessToken")
    kept = note()
    out = {"mode": "none", "seconds_left": None, "error": str(kept.get("error") or ""),
           "plan": str(oauth.get("subscriptionType") or "")}
    if not (isinstance(token, str) and token):
        return out
    expires = oauth.get("expiresAt")
    if isinstance(expires, (int, float)) and not isinstance(expires, bool) and expires > 0:
        out["seconds_left"] = expires / 1000.0 - now
    borrowed = kept.get("mark") == _mark(token)
    if not borrowed and str(oauth.get("refreshToken") or "").strip():
        out.update(mode="own", error="")
    else:
        # Ours from brAIn, or a file that cannot renew itself either way.
        out["mode"] = "brain" if borrowed else "none"
    return out


class BrainLogin:
    def __init__(self, token_file: Path, *, fetch=None, find_host=None, now=time.time):
        self.token_file = Path(token_file)
        self.fetch = fetch or self._fetch
        self.find_host = find_host or self._find_host
        self.now = now
        self.lock = threading.Lock()
        self._host = None
        self._peeked = 0.0

    # ------------------------------------------------------------ brAIn

    def _find_host(self) -> str | None:
        """brAIn's hostname on the add-ons' network, from the Supervisor:
        its slug (the repository's hash in front of `brain`) with `_` as `-`."""
        fixed = os.environ.get("BROWSER_BRAIN_HOST", "").strip()
        if fixed:
            return fixed
        token = os.environ.get("SUPERVISOR_TOKEN", "")
        if not token:
            return None
        req = urllib.request.Request("http://supervisor/supervisor/info",
                                     headers={"Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(req, timeout=10) as res:  # noqa: S310 - the Supervisor
                rows = (json.loads(res.read().decode()).get("data") or {}).get("addons") or []
        except (OSError, ValueError):
            return None
        for row in rows:
            slug = str((row or {}).get("slug") or "")
            name = str((row or {}).get("name") or "").strip().lower()
            if (slug == "brain" or slug.endswith("_brain")) and name == "brain":
                return slug.replace("_", "-")
        return None

    def _fetch(self, need_s: float, renew: bool) -> tuple[int, dict]:
        """(status, answer) from brAIn; status 0 when it could not be asked."""
        self._host = self._host or self.find_host()
        if not self._host:
            return 0, {"error": "brAIn could not be found to borrow its Claude sign-in."}
        try:
            token = self.token_file.read_text(encoding="utf-8").strip()
        except OSError:
            return 0, {"error": "This app's token could not be read."}
        url = (f"http://{self._host}:{BRAIN_PORT}/api/sibling/claude-login"
               f"?need={int(need_s)}")
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}",
                                                   "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60 if renew else 15) as res:  # noqa: S310
                return res.status, json.loads(res.read().decode() or "{}")
        except urllib.error.HTTPError as exc:
            try:
                body = json.loads(exc.read().decode() or "{}")
            except ValueError:
                body = {}
            if exc.code == 404:
                body = {"error": "This brAIn is too old to share its Claude sign-in; "
                                 "update brAIn."}
            return exc.code, body if isinstance(body, dict) else {}
        except (OSError, ValueError) as exc:
            self._host = None
            return 0, {"error": "brAIn did not answer when asked for its Claude sign-in: it is "
                                f"stopped or still starting ({getattr(exc, 'reason', exc)}). "
                                "Start brAIn, or wait a minute, and try again."}

    def tell(self, path: str, body: dict, timeout: float = 30) -> tuple[int, dict]:
        """POST `body` to brAIn's panel at `path`, with this add-on's token:
        (status, answer), status 0 when brAIn could not be asked. Used for
        the picture sent to a phone when an errand stops to ask."""
        self._host = self._host or self.find_host()
        if not self._host:
            return 0, {"error": "brAIn could not be found."}
        try:
            token = self.token_file.read_text(encoding="utf-8").strip()
        except OSError:
            return 0, {"error": "This app's token could not be read."}
        req = urllib.request.Request(
            f"http://{self._host}:{BRAIN_PORT}{path}", data=json.dumps(body).encode(),
            method="POST", headers={"Authorization": f"Bearer {token}",
                                    "Content-Type": "application/json",
                                    "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as res:  # noqa: S310
                answer = json.loads(res.read().decode() or "{}")
                return res.status, answer if isinstance(answer, dict) else {}
        except urllib.error.HTTPError as exc:
            try:
                answer = json.loads(exc.read().decode() or "{}")
            except ValueError:
                answer = {}
            return exc.code, answer if isinstance(answer, dict) else {}
        except (OSError, ValueError) as exc:
            self._host = None
            return 0, {"error": f"brAIn did not answer ({getattr(exc, 'reason', exc)})."}

    # ------------------------------------------------------------ borrow

    def _borrow(self, need_s: float, renew: bool) -> str:
        """Ask brAIn and write what it lends. "" or the sentence why not."""
        status, answer = self.fetch(need_s, renew)
        oauth = answer.get("claudeAiOauth") if isinstance(answer, dict) else None
        token = oauth.get("accessToken") if isinstance(oauth, dict) else None
        if status == 200 and isinstance(token, str) and token:
            oauth = {k: v for k, v in oauth.items() if not k.lower().startswith("refresh")}
            path = credentials_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            browser_atomic.write_json(path, {"claudeAiOauth": oauth})
            browser_atomic.write_json(note_path(), {"mark": _mark(token), "error": "",
                                                    "at": self.now()})
            return ""
        why = str((answer or {}).get("error") or "brAIn would not lend its Claude sign-in.")[:500]
        kept = note()
        try:
            note_path().parent.mkdir(parents=True, exist_ok=True)
            browser_atomic.write_json(note_path(), {**kept, "error": why, "at": self.now()})
        except OSError:
            pass
        return why

    def ensure(self, need_s: float) -> str | None:
        """Before an errand: None when Claude Code has a sign-in that will
        last it, else the sentence that fails the errand."""
        with self.lock:
            now = state(self.now())
            if now["mode"] == "own":
                return None
            why = self._borrow(need_s + SPARE_S, renew=True)
            if not why:
                return None
            left = now["seconds_left"]
            if now["mode"] == "brain" and (left is None or left > SPARE_S):
                # brAIn could not be asked just now, and the token already
                # here still has time on it: let the errand try.
                log.warning("Could not refresh the sign-in from brAIn (%s); using the "
                            "one already here", why)
                return None
            return ("Claude Code in this app has no sign-in to use. " + why +
                    " Or sign in here instead: setup step 3.")

    def peek(self) -> None:
        """On the page's timer: keep the setup step true without renewing
        anything. Asks brAIn only when there is no sign-in here, or the
        borrowed one is about to run out, and at most once a minute."""
        with self.lock:
            now = state(self.now())
            left = now["seconds_left"]
            if now["mode"] == "own" or (
                    now["mode"] == "brain" and (left is None or left > SOON_S)):
                return
            if self.now() - self._peeked < PEEK_EVERY_S:
                return
            self._peeked = self.now()
            self._borrow(0, renew=False)
