"""Whether a push Home Assistant took was then refused on its way to a phone.

The companion app's notify call answers "fine" whatever the phone maker's
push service said: a refusal is only a line in Home Assistant's own log.
So after a send to a phone this reads that log and matches a line by who
wrote it and when, never by its wording, which belongs to somebody else's
server. A log that cannot be read says nothing about the message.

Most refusals are logged before the notify call returns (`refused_now`). A
phone on the local push channel is given ten seconds to confirm first and
only then is the push service asked, so a refusal can come between
`CONFIRM_S` and `LATE_S` after the call (`refused_later`).
"""
from __future__ import annotations

import asyncio
import collections
import logging
import re
import time
import unicodedata

log = logging.getLogger("brain.push_check")

# The two modules of Home Assistant's that send to a phone. The rest of the
# companion app's integration logs about things that are not a push.
LOGGERS = ("homeassistant.components.mobile_app.notify",
           "homeassistant.components.mobile_app.push_notification")
PREFIX = "mobile_app_"
# Between the call's answer and its line in the log, which a second thread
# writes; and how long after the answer a refusal can still come.
SETTLE_S = 0.5
CONFIRM_S = 9.0
LATE_S = 25.0
SLACK_S = 0.5
READ_S = 10
REASON_CHARS = 160
# What Home Assistant puts after every reason the push service gave.
_NOT_OURS = " This message is generated externally to Home Assistant."

# When brAIn's own last calls ran, `(from, to)`: a line inside one is about
# that message, and never a late word on the one before it.
_CALLS: collections.deque = collections.deque(maxlen=50)


class Refused(RuntimeError):
    """The push service would not take a message, in its own words."""


def sends_push(service: str) -> bool:
    """Whether this notify service is one phone's companion app."""
    return str(service or "").strip().removeprefix("notify.").startswith(PREFIX)


def _bare(text) -> str:
    """A name with everything but its letters and digits gone: Home
    Assistant turns "Sam's iPhone" into a service name in more than one
    way, and all of them agree on those."""
    plain = unicodedata.normalize("NFKD", str(text or "").lower())
    return re.sub(r"[^a-z0-9]", "", plain)


def _named(text: str, phones: list[str]) -> str:
    """The phone a line names, or "". The longest name wins: a line about
    "iPhone 2" is not about "iPhone"."""
    return _bare(max((p for p in phones if p and p in text), key=len,
                     default=""))


def refusal(entries, service: str, since: float, until: float,
            phones=(), calls=()) -> str:
    """The reason on the line in Home Assistant's log that refused a push to
    `service` between two moments, or "".

    `entries` is `system_log/list`'s answer, `phones` the companion apps'
    own names, and `calls` the times of other calls, whose lines are theirs.
    Most lines name no phone. One that names another phone is about that
    one, and so is whatever was logged in the same second.
    """
    mine = _bare(str(service or "").strip().removeprefix("notify.")
                 .removeprefix(PREFIX))
    phones = [str(p) for p in phones or () if p]
    known = mine in {_bare(p) for p in phones}
    lines = []
    for entry in entries or ():
        if not isinstance(entry, dict) or entry.get("name") not in LOGGERS:
            continue
        at = entry.get("timestamp")
        if isinstance(at, bool) or not isinstance(at, (int, float)) \
                or not since - SLACK_S <= at <= until + SLACK_S \
                or any(a <= at <= b + SLACK_S for a, b in calls):
            continue
        said = entry.get("message")
        # One row per line of Home Assistant's code, its newest words last.
        said = str((said[-1] if said else "") if isinstance(said, list)
                   else said or "").strip()
        lines.append((at, said, _named(said, phones)))
    others = [at for at, _said, who in lines
              if who and who != mine and known]
    ours = [ln for ln in lines
            if ln[2] == mine or not any(abs(ln[0] - at) < 1 for at in others)]
    if not ours:
        return ""
    # The reason is on the line that names nobody; the one that names the
    # phone is the count of what it was sent today.
    ours.sort(key=lambda ln: (ln[2] == mine, ln[0]))
    return (ours[0][1].removesuffix(_NOT_OURS).strip()[:REASON_CHARS]
            or "The phone's push service refused it.")


async def _look(service: str, since: float, until: float, calls=()) -> str:
    import aiohttp  # noqa: PLC0415
    import ha_data  # noqa: PLC0415 — it calls this module

    try:
        async with aiohttp.ClientSession() as session:
            rows = await ha_data._ws_calls(session, [
                {"type": "system_log/list"},
                {"type": "config_entries/get", "domain": "mobile_app"}],
                timeout=READ_S)
        entries, apps = (r.get("result") for r in rows)
        return refusal(entries, service, since, until, [
            a.get("title") for a in apps or () if isinstance(a, dict)], calls)
    except Exception as exc:  # noqa: BLE001 — not knowing is not a refusal
        log.debug("could not read Home Assistant's log after a push: %s", exc)
        return ""


async def refused_now(service: str, since: float, until: float = 0.0,
                      beside=()) -> str:
    """Why the push just sent to `service` was refused, or "". `since` is
    when the call was made; asked once it has answered, which was now unless
    `until` says when. `beside` are the times of the calls made straight
    before and after it, for a message somebody else sent to several
    phones: a line inside one of those is about that phone."""
    if not sends_push(service):
        return ""
    until = until or time.time()
    _CALLS.append((since, until))
    await asyncio.sleep(max(0.0, until + SETTLE_S - time.time()))
    return await _look(service, since, until,
                       [(a, b - SLACK_S) for a, b in beside])


async def refused_later(service: str, sent_at: float) -> str:
    """The same for a refusal that came after the call answered, at
    `sent_at`. Waits the whole time one can take."""
    if not sends_push(service):
        return ""
    await asyncio.sleep(max(0.0, sent_at + LATE_S - time.time()))
    return await _look(service, sent_at + CONFIRM_S, sent_at + LATE_S,
                       tuple(_CALLS))


__all__ = ["LATE_S", "LOGGERS", "Refused", "refusal", "refused_later",
           "refused_now", "sends_push"]
