"""One study session a week, asked for at night by brAIn itself.

The built-in topics (`brain-learn.sh`'s CURRICULUM) were studied once at
set-up, or when a person asked, and never again: what brAIn knew of the
heating was what it had looked like in the week it was installed. So once a
week, in the overnight window, one request goes to the same queue a
person's does (`onboarding.request_study`) with no topic, which is "the one
studied longest ago": seven topics, so each comes round in seven weeks.

What decides: the Learning loop switch, the three gates every unattended run
answers to (the caller's `held`), and a request already waiting. One held
back is asked for on a later night rather than skipped to the next week.
Stdlib and this panel's own stores only.
"""
from __future__ import annotations

import json
import time

import features
import onboarding
import schedule_store

EVERY_S = 7 * 86400
STAMP_KEY = "study_asked"


def _studied() -> int:
    """When a session on a built-in topic last ended well, or 0."""
    try:
        data = json.loads(onboarding.CURRICULUM_FILE.read_text(encoding="utf-8"))
        return max((int(v.get("ts") or 0) for v in data.values()
                    if isinstance(v, dict)), default=0)
    except (OSError, ValueError, TypeError, AttributeError):
        return 0


def waiting(now: float) -> bool:
    """Whether a request is queued or being run now. A session a restart cut
    off leaves its `.running` file behind, which is nothing after a day."""
    folder = onboarding.STUDY_REQUESTS_DIR
    try:
        return any(folder.glob("*.json")) or any(
            now - p.stat().st_mtime < 86400
            for p in folder.glob("*.json.running"))
    except OSError:
        return False


def next_at(now: float | None = None) -> int:
    """When the next one is due: a week after the last this asked for, or,
    before there was one, a week after the newest study of a built-in topic
    (the opening ones), so a new install is not studied twice in a week."""
    now = time.time() if now is None else now
    last = schedule_store.get(STAMP_KEY) or _studied()
    return int(min(last, now) + EVERY_S) if last else int(now)


def on() -> bool:
    return bool(features.learning_on() and onboarding.is_onboarded())


def ask(now: float, held: str = "") -> bool:
    """Queue this week's session if it is due and nothing holds it."""
    if held or now < next_at(now) or not on() or waiting(now):
        return False
    # Stamped first: a queue that cannot be written must not be a request
    # every ten minutes once it can.
    schedule_store.set(STAMP_KEY, now)
    onboarding.request_study("", tag="weekly")
    return True


def status(now: float | None = None, held: str = "") -> dict:
    """What ⚙ › Features says under the switch: when the next one is due,
    and what keeps a due one waiting."""
    now = time.time() if now is None else now
    if not on():
        return {}
    due = next_at(now)
    return {"next_at": max(due, int(now)), "due": due <= now,
            "held": held if due <= now else ""}
