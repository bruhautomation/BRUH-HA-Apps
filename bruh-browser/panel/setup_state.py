"""The five setup steps, each read from the real state on disk.

Nothing here is a flag the panel set when somebody pressed a button: a step
is done when the thing it asks for is there.

The numbers are the order the page shows them in, top to bottom: Claude
Code's sign-in first, because both ways of driving the browser need it,
then the extension's steps. Errands (`setup_step`), their sentences and
brAIn name a step by this number.

1. Claude Code is signed in with a Claude account: `~/.claude/.credentials.json`
   carries a `claudeAiOauth` token, its own or the one borrowed from brAIn
   (`brain_login`), and the step says which. An API key (in `~/.claude.json` or the
   environment) is called out, because it keeps the Chrome integration off.
2. The Claude extension is in Chrome's profile
   (`Default/Extensions/<id>/<version>/manifest.json`), at a version the docs
   accept (1.0.36 or later), and not switched off in the profile's
   preferences when they say so.
3. The extension is signed in to claude.ai. That lives inside the
   extension's own storage, which nothing outside it can read, so this step
   is proved by the Test (step 5) and said to be unknown until then — never
   claimed.
4. The extension acts without asking in this Chrome. Every errand tells it
   so (`runner.environment`: `CLAUDE_CHROME_PERMISSION_MODE`), but whether
   the extension honours that for a script, and what its own settings or
   per-site permissions say, cannot be read from outside it: so this step is
   "Not proved yet" until a Test runs without the extension asking, and
   "Not yet" when the latest errand was stopped by the extension's own prompt.
5. The last Test errand, as it ended.

`HOME` is read at call time so a test can point it anywhere.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import brain_login

EXTENSION_ID = "fcoeoabgfenejglbffodgkkbkcdhcgfn"
MIN_EXTENSION = (1, 0, 36)
NATIVE_HOST = "com.anthropic.claude_code_browser_extension.json"


def _home() -> Path:
    return Path(os.environ.get("HOME", "/data/home"))


def _version_tuple(text: str) -> tuple[int, ...]:
    out = []
    for part in str(text).split("."):
        try:
            out.append(int(part))
        except ValueError:
            break
    return tuple(out)


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def extension() -> dict:
    profile = _home() / ".config" / "google-chrome"
    root = profile / "Default" / "Extensions" / EXTENSION_ID
    versions = []
    try:
        for child in root.iterdir():
            manifest = _read_json(child / "manifest.json")
            if isinstance(manifest, dict) and manifest.get("version"):
                versions.append(str(manifest["version"]))
    except OSError:
        pass
    version = max(versions, key=_version_tuple) if versions else ""
    enabled = None
    for prefs_name in ("Secure Preferences", "Preferences"):
        prefs = _read_json(profile / "Default" / prefs_name)
        row = (((prefs or {}).get("extensions") or {}).get("settings") or {}).get(EXTENSION_ID)
        if isinstance(row, dict) and "state" in row:
            enabled = row.get("state") == 1
            break
        if isinstance(row, dict) and "disable_reasons" in row:
            enabled = not row.get("disable_reasons")
            break
    host = (profile / "NativeMessagingHosts" / NATIVE_HOST).is_file()
    if not version:
        status, detail = "not_yet", (
            "The Claude extension is not in this Chrome yet. It is normally "
            "installed by itself within a minute of Chrome starting; if it is "
            "not, open the Web Store page and press Add to Chrome.")
    elif _version_tuple(version) < MIN_EXTENSION:
        status, detail = "not_yet", (
            f"The Claude extension is version {version}; Claude Code needs "
            "1.0.36 or later. Chrome updates it by itself; open the extensions "
            "page and press Update to hurry it.")
    elif enabled is False:
        status, detail = "not_yet", ("The Claude extension is installed but switched "
                                     "off. Open the extensions page and switch it on.")
    else:
        status, detail = "done", f"Claude extension {version} is installed."
    return {"status": status, "detail": detail, "version": version,
            "enabled": enabled, "native_host": host}


def claude_code() -> dict:
    home = _home()
    creds = _read_json(home / ".claude" / ".credentials.json")
    oauth = (creds or {}).get("claudeAiOauth") if isinstance(creds, dict) else None
    config = _read_json(home / ".claude.json")
    api_key = bool(os.environ.get("ANTHROPIC_API_KEY")) or bool(
        isinstance(config, dict) and config.get("primaryApiKey"))
    lent = brain_login.state()
    if isinstance(oauth, dict) and oauth.get("accessToken"):
        plan = str(oauth.get("subscriptionType") or "").strip()
        if lent["mode"] == "brain":
            left = lent["seconds_left"]
            if left is not None and left <= 0 and lent["error"]:
                # Borrowed, run out, and brAIn would not lend a new one.
                return {"status": "not_yet", "plan": plan, "detail": (
                    "The sign-in borrowed from brAIn has run out. " + lent["error"] +
                    " Or sign in here instead.")}
            detail = "Claude Code uses brAIn's Claude sign-in" + (
                f" ({plan} plan)" if plan else "") + ": nothing to do here."
        else:
            detail = "Claude Code is signed in with a Claude account" + (
                f" ({plan} plan)." if plan else ".")
        if api_key:
            detail += (" An API key is also set, and an API key keeps the Chrome "
                       "integration off: sign in again with /login and choose your "
                       "Claude account.")
        return {"status": "done" if not api_key else "not_yet", "detail": detail,
                "plan": plan}
    if api_key:
        return {"status": "not_yet", "plan": "", "detail": (
            "Claude Code has an API key, which keeps the Chrome integration off. "
            "Open the sign-in window, type /login and choose your Claude account "
            "(a paid plan).")}
    return {"status": "not_yet", "plan": "", "detail": (
        "Claude Code is not signed in. " + (lent["error"] + " Or sign in here instead."
                                            if lent["error"] else "")).strip()}


def acting(last_test: dict | None, last_blocked: dict | None) -> dict:
    test = last_test or {}
    blocked = last_blocked or {}
    tested_at = float(test.get("finished_at") or 0) if test.get("state") == "done" else 0
    blocked_at = float(blocked.get("finished_at") or 0)
    if blocked and blocked_at >= tested_at:
        return {"status": "not_yet", "detail": (
            "An errand was stopped because the Claude extension asked for permission "
            "in its own side panel. Answer it there, or allow the site on the "
            "extension's site permissions page, then press Test.")}
    if tested_at:
        return {"status": "done", "detail": (
            "Every errand tells the extension to act without asking in this Chrome, "
            "and the last Test ran without it asking.")}
    return {"status": "unknown", "detail": (
        "Every errand tells the extension to act without asking in this Chrome; the "
        "Test proves the extension went along with it.")}


def passed(test: dict) -> dict:
    """A passed Test, for its row: that it passed and when. The Test's own
    report is the model's first-person account, so it rides separately for
    the page to fold away, never as the row's sentence."""
    return {"status": "done", "detail": "The Test passed.",
            "at": test.get("finished_at") or test.get("created_at"),
            "report": str(test.get("answer") or "")}


def steps(last_test: dict | None, last_blocked: dict | None = None) -> list[dict]:
    """The five steps, in order, for the page."""
    ext = extension()
    code = claude_code()
    test = last_test or {}
    state = test.get("state")
    test_step = test.get("setup_step")
    if state == "done":
        signed = {"status": "done", "detail": "Proved by the last Test: the extension "
                                              "answered Claude Code."}
        tested = passed(test)
    elif state in ("failed", "needs_you", "stopped"):
        tested = {"status": "not_yet",
                  "detail": test.get("error") or test.get("needs_you")
                  or "The last Test did not finish."}
        signed = ({"status": "not_yet", "detail": tested["detail"]} if test_step == 3
                  else {"status": "unknown", "detail": (
                      "Cannot be read from outside the extension; the Test "
                      "proves it.")})
    elif state in ("queued", "running"):
        tested = {"status": "running", "detail": test.get("progress") or "Testing…"}
        signed = {"status": "unknown", "detail": "The Test running now will prove it."}
    else:
        tested = {"status": "not_yet", "detail": "Not tested yet."}
        signed = {"status": "unknown", "detail": (
            "Cannot be read from outside the extension; the Test proves it.")}
    return [
        {"n": 1, "title": "Sign Claude Code in", **code},
        {"n": 2, "title": "Install the Claude extension", **ext},
        {"n": 3, "title": "Sign the extension in to claude.ai", **signed},
        {"n": 4, "title": "Let it act without asking", **acting(last_test, last_blocked)},
        {"n": 5, "title": "Test", **tested},
    ]


def direct(steps_now: list[dict], last_test: dict | None,
           driven: dict | None = None) -> dict:
    """Direct control (the screen, mouse and keyboard) needs one thing of the
    five: Claude Code signed in, with any plan sign-in. Its Test is optional:
    an errand driven like a person that took a step on the screen (`driven`,
    `Errands.last_driven`) proves the same thing, so it counts as the Test
    passing, with when. Ready is the sign-in alone."""
    code = next((s for s in steps_now if s.get("n") == 1), {})
    test = last_test or {}
    state = test.get("state")
    proof = driven if driven and (driven.get("created_at") or 0) > (
        test.get("created_at") or 0) else None
    if state in ("queued", "running"):
        tested = {"status": "running", "detail": test.get("progress") or "Testing…"}
    elif state == "done":
        tested = passed(test)
    elif proof:
        steps = int(proof.get("steps") or 0)
        tested = {"status": "done", "at": proof.get("finished_at") or proof.get("created_at"),
                  "detail": f"An errand drove the screen like a person ({steps} step"
                            f"{'' if steps == 1 else 's'}), which is what the Test checks."}
    elif state:
        tested = {"status": "not_yet", "detail": test.get("error") or test.get("needs_you")
                  or "The last Test did not finish."}
    else:
        tested = {"status": "optional",
                  "detail": "The first errand driven like a person proves this "
                            "too. Run it to check, before a real errand, that Claude Code "
                            "can see and use this screen."}
    return {"signed_in": code.get("status") == "done",
            "sign_in_detail": code.get("detail") or "",
            "test": tested,
            "ready": code.get("status") == "done"}
