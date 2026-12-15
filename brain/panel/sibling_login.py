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
import re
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


# ---------------------------------------------------------------------------
# A stuck errand's picture, on its way to a phone
# ---------------------------------------------------------------------------
# BRUH Browser has no Home Assistant access of its own, and brAIn already
# holds the household's notifier, so when an errand stops to ask a person
# (a sign-in, a CAPTCHA, a code, a question) BRUH Browser hands brAIn the
# question and a picture of its screen (`POST /api/sibling/browser-help`,
# the same token as the sign-in above) and brAIn sends it on. The picture is
# of a browser signed in to the household's sites, so it is kept only as
# long as a notification needs it: under /media, which Home Assistant serves
# to signed-in users only, with a name nobody can guess, a day at most and
# only the last few.

HELP_DIR = os.environ.get("BRAIN_BROWSER_HELP_DIR", "/media/brain/browser-help")
HELP_URL = os.environ.get("BRAIN_BROWSER_HELP_URL", "/media/local/brain/browser-help")
HELP_KEEP = 12
HELP_KEEP_S = 24 * 3600
HELP_MAX_IMAGE = 3 * 1024 * 1024
HELP_EVERY_S = 15            # at most one message in this many seconds
HELP_KINDS = {
    "sign_in": "It needs you to sign in.",
    "captcha": "It hit an \"are you human\" check.",
    "verification": "It needs a verification code or a confirmation from you.",
    "dialog": "A pop-up is in its way.",
    "extension": "The Claude extension is asking for permission.",
    "choice": "It needs you to choose.",
    "confirm": "It needs a yes or a no.",
    "other": "It has a question for you.",
}


def _one_line(text, limit: int) -> str:
    return " ".join("".join(c if c.isprintable() else " " for c in str(text or "")).split())[:limit]


def help_message(body: dict) -> tuple[str, str]:
    """(title, message) for the phone. The question is text an errand wrote
    after reading web pages: one line, cut short, said as its question."""
    kind = str(body.get("kind") or "other")
    lead = HELP_KINDS.get(kind, HELP_KINDS["other"])
    asked = _one_line(body.get("text"), 300)
    options = [_one_line(o, 60) for o in body.get("options") or [] if _one_line(o, 60)][:4]
    errand = _one_line(body.get("errand"), 80)
    message = lead + (f" {asked}" if asked else "")
    if options:
        message += " Options: " + "; ".join(options) + "."
    if human_code(body):
        message += (" If you are there, press Yes, I'm here and it ticks the box for "
                    "you; or tap to open the browser.")
    else:
        message += " Tap to open the browser."
    return ("BRUH Browser is waiting for you" + (f": {errand}" if errand else ""))[:120], message


# The "Yes, I'm here" button on an errand stopped at a plain "are you human"
# checkbox (owner: "if you see that, could you ask me, and then if I say yes
# click it"). BRUH Browser sends a one-time code with the request for help;
# it rides only in the button's action id, and a tap of that button (Home
# Assistant's `mobile_app_notification_action`) is the only thing that hands
# it back (`/api/tasks/<id>/human-check` on BRUH Browser). brAIn's model and
# tools never see it, so nothing but a person's tap can answer the check.
HUMAN_ACTION = "bruh_browser_human"
HUMAN_KEEP_S = 600
_TASK_ID = re.compile(r"^[a-f0-9]{6,32}$")
_CODE = re.compile(r"^[a-f0-9]{32}$")


def human_code(body) -> str:
    """The one-time code a request for help carries, or ""."""
    check = body.get("human_check") if isinstance(body, dict) else None
    code = str(check.get("code") or "") if isinstance(check, dict) else ""
    return code if _CODE.match(code) else ""


def human_action(task, code) -> str:
    """The button's action id, or "" when either part is not well formed."""
    task, code = str(task or ""), str(code or "")
    if not (_TASK_ID.match(task) and _CODE.match(code)):
        return ""
    return f"{HUMAN_ACTION}.{task}.{code}"


def parse_human_action(action) -> tuple[str, str] | None:
    """`bruh_browser_human.<task>.<code>` as (task, code); None otherwise.
    The companion app fires one event for every button in the house."""
    parts = str(action or "").split(".")
    if len(parts) != 3 or parts[0] != HUMAN_ACTION:
        return None
    return (parts[1], parts[2]) if human_action(parts[1], parts[2]) else None


def help_panel_path(slug) -> str:
    """The Home Assistant route to BRUH Browser's page, from its slug."""
    slug = str(slug or "")
    ok = (0 < len(slug) <= 80 and all(c.isalnum() or c in "_-" for c in slug)
          and slug.lower() == slug and (slug == "bruh-browser" or slug.endswith("_bruh-browser")))
    return f"/hassio/ingress/{slug}" if ok else ""


def help_image(encoded, directory: str = "", now: float | None = None) -> str:
    """Store the picture → the path a companion app fetches it from, or ""
    (no picture, not a JPEG, too big, or nowhere to keep it)."""
    import base64
    import binascii
    import secrets
    now = time.time() if now is None else now
    directory = directory or HELP_DIR
    if not isinstance(encoded, str) or not encoded or len(encoded) > HELP_MAX_IMAGE * 4 // 3 + 8:
        return ""
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        return ""
    if len(data) > HELP_MAX_IMAGE or data[:3] != b"\xff\xd8\xff":
        return ""
    try:
        os.makedirs(directory, exist_ok=True)
        help_prune(directory, now, keep=HELP_KEEP - 1)
        name = f"{secrets.token_urlsafe(18)}.jpg"
        path = os.path.join(directory, name)
        with open(path, "wb") as fh:
            fh.write(data)
    except OSError:
        return ""
    return f"{HELP_URL}/{name}"


def help_prune(directory: str = "", now: float | None = None, keep: int = HELP_KEEP) -> int:
    """Drop pictures older than a day and all but the newest few → how many."""
    now = time.time() if now is None else now
    directory = directory or HELP_DIR
    try:
        rows = sorted(((os.path.getmtime(os.path.join(directory, n)), n)
                       for n in os.listdir(directory) if n.endswith(".jpg")), reverse=True)
    except OSError:
        return 0
    gone = 0
    for index, (mtime, name) in enumerate(rows):
        if index >= max(0, keep) or now - mtime > HELP_KEEP_S:
            try:
                os.unlink(os.path.join(directory, name))
                gone += 1
            except OSError:
                pass
    return gone
