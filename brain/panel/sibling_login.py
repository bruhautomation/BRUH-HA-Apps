"""One Claude sign-in for the BRUH add-ons that need the account itself.

brAIn already shares a login through `/config/.brain/secrets/claude_auth.json`
(`engine.share_auth`), and that file can only ever hold an API key or a
`claude setup-token` token: enough to run Claude, and by design NOT the
account's session. BRUH Browser cannot use it. Claude in Chrome works only
with a claude.ai account sign-in, and an API key or a setup-token switches
it off, so the owner had to sign Claude Code in a second time inside BRUH
Browser ("I'm logged in to brAIn. Shouldn't they be sharing sessions?").

This is the other half: brAIn LENDS the account sign-in's current access
token to BRUH Browser, on request, and stays the only holder of the refresh
token and the only one that renews.

* **Who may ask.** Only a caller that presents BRUH Browser's own token
  (`/config/.bruh_browser/api_token`, the secret brAIn already uses to call
  BRUH Browser) as a bearer token. No token file, a short one, or the wrong
  token is a refusal; the peer's address is not trusted for anything.
* **What leaves.** The `claudeAiOauth` block of Claude Code's own
  `.credentials.json` with every refresh field removed: an access token that
  lives for hours, its expiry, its scopes and the plan. A refresh token may
  be single-use, and two holders renewing it would sign each other out.
* **What does not.** A panel-store or `ha login` token (setup-token) and an
  API key are never lent: they are what keeps Chrome off. The answer says so
  in a sentence the person can act on.
* **Fresh enough.** The caller says how long it needs the token for
  (`need`, an errand's time limit). When less is left, the renewal is asked
  of the usage tracker's own code (`usage-limits-tracker.py --renew-under`),
  which is the one place that performs the refresh grant and writes the file
  back with the CLI's compare-and-swap.
"""
from __future__ import annotations

import hmac
import json
import os
import time

BROWSER_TOKEN_FILE = os.environ.get("BRAIN_BROWSER_TOKEN_FILE",
                                    "/config/.bruh_browser/api_token")
# Never lent: what mints the next access token.
WITHHELD = ("refreshToken", "refreshTokenExpiresAt")
MIN_LEFT_S = 5 * 60          # a token with less than this left is not worth lending
MAX_NEED_S = 4 * 3600        # the longest a caller may ask a token to last
NOT_ACCOUNT = (
    "brAIn is signed in with a token that can run Claude but cannot drive Chrome. "
    "In brAIn, open Settings, Claude account, and sign in with your Claude account "
    "(not a token); BRUH Browser then uses that sign-in by itself.")
NOT_SIGNED_IN = (
    "brAIn is not signed in to Claude with an account. In brAIn, open Settings, "
    "Claude account, and sign in with your Claude account; BRUH Browser then uses "
    "that sign-in by itself.")
EXPIRED = (
    "brAIn's Claude sign-in has run out and could not be renewed just now. Ask brAIn "
    "anything in its chat, which renews it, then try again; if brAIn asks you to "
    "sign in again, do.")
# Why the renewal did not happen, by the tracker's one word for it.
EXPIRED_WHY = {
    "rate_limited": (
        "brAIn's Claude sign-in has run out, and Anthropic is limiting how often it "
        "can be renewed right now. Ask brAIn anything in its chat, which renews it "
        "another way, then try again."),
    "rejected": (
        "brAIn's Claude sign-in has ended and Anthropic will not renew it. In brAIn, "
        "open Settings, Claude account, and press Sign in again."),
}


def caller_ok(header: str, token_file: str = "") -> bool:
    """True only for a bearer token equal to BRUH Browser's own."""
    try:
        with open(token_file or BROWSER_TOKEN_FILE, encoding="utf-8") as fh:
            want = fh.read().strip()
    except OSError:
        return False
    header = str(header or "")
    if len(want) < 32 or not header.startswith("Bearer "):
        return False
    return hmac.compare_digest(header[7:].strip().encode(), want.encode())


def _oauth(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    oauth = data.get("claudeAiOauth") if isinstance(data, dict) else None
    return oauth if isinstance(oauth, dict) else None


def seconds_left(path: str, now: float | None = None) -> float | None:
    """How long the account access token in `path` still lives; None when
    there is no account sign-in there, a large number when it records no
    expiry."""
    oauth = _oauth(path)
    token = (oauth or {}).get("accessToken")
    if not (isinstance(token, str) and token.startswith("sk-ant-")):
        return None
    expires = oauth.get("expiresAt")
    if isinstance(expires, bool) or not isinstance(expires, (int, float)) or expires <= 0:
        return float(MAX_NEED_S * 10)
    return expires / 1000.0 - (now if now is not None else time.time())


def need_seconds(raw) -> float:
    try:
        need = float(raw)
    except (TypeError, ValueError):
        need = 0.0
    return max(float(MIN_LEFT_S), min(need, float(MAX_NEED_S)))


def lend(path: str, *, other_sign_in: bool = False, renewal: str = "",
         now: float | None = None) -> tuple[int, dict]:
    """(HTTP status, answer) for a caller already checked with `caller_ok`.

    `other_sign_in`: brAIn holds a token or an API key in another store, so
    "not signed in" would be the wrong sentence."""
    left = seconds_left(path, now)
    if left is None:
        return 409, {"ok": False, "reason": "not_account" if other_sign_in else "not_signed_in",
                     "error": NOT_ACCOUNT if other_sign_in else NOT_SIGNED_IN}
    if left < MIN_LEFT_S:
        return 503, {"ok": False, "reason": "expired", "renewal": renewal,
                     "error": EXPIRED_WHY.get(renewal, EXPIRED)}
    oauth = {k: v for k, v in (_oauth(path) or {}).items() if k not in WITHHELD}
    return 200, {"ok": True, "claudeAiOauth": oauth, "seconds_left": int(left)}
