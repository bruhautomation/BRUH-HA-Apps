"""`brain.notify`: say something by what kind of message it is.

An automation names a kind and never a phone. Which phones hear that kind, how
it sounds and which hours it waits through are the table in brAIn's settings
(`panel/notify_kinds.py`), which the add-on works out and publishes in its
status file every minute.

**Home Assistant sends it, here and now.** A leak alarm that moved to this
action must not wait for an add-on to read a file, or go unsaid while that
add-on is stopped, so the last published table is used however old it is. What
the add-on does is what only it can: keep a message for the end of the quiet
hours, write each phone's line in the delivery history, and find out whether
the phone's push service took it.

**A message is never lost quietly.** With no phone set, when no phone took it,
or when a safety message missed one, it is a notification in Home Assistant
itself. A delivery that failed is not an error to the automation, whose next
step may be the one that matters.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall

from .const import SHARED_DIR
from .requests import write_notify_request
from .status_mirror import MAX_BYTES, STATUS_FILENAME

_LOGGER = logging.getLogger(__name__)

SERVICE = "notify"
KINDS = ("safety", "chores", "kids", "info")
# The companion app gives a phone ten seconds to confirm on the local channel
# and then asks the push service, which gets ten of its own.
SEND_S = 30


def _words(value) -> str:
    """A message as text: a template may hand over a number."""
    said = "" if value is None else str(value).strip()
    if not said:
        raise vol.Invalid("message is empty")
    return said


NOTIFY_SCHEMA = vol.Schema(
    {
        vol.Required("message"): _words,
        vol.Optional("title", default=""): vol.Coerce(str),
        vol.Optional("kind", default="info"): vol.In(KINDS),
    }
)


def read_route(path: str, kind: str) -> tuple[list[dict], list | None]:
    """The phones a kind goes to, each `{"service", "data"}`, and its quiet
    hours, off the add-on's status file. Blocking. Nothing there is nobody to
    send to, never a guess."""
    try:
        if os.stat(path).st_size > MAX_BYTES:
            return [], None
        with open(path, encoding="utf-8") as fh:
            row = json.load(fh)["notify"][kind]
        phones = [{"service": str(p["service"]), "data": dict(p.get("data") or {})}
                  for p in row["phones"]]
        quiet = row.get("quiet")
    except (OSError, ValueError, KeyError, TypeError):
        return [], None
    if not (isinstance(quiet, list) and len(quiet) == 2
            and all(isinstance(h, int) for h in quiet)):
        quiet = None
    return phones, quiet


def in_quiet(quiet: list | None, hour: int) -> bool:
    """Whether an hour of the house's clock is inside `[start, end)`."""
    if not quiet:
        return False
    start, end = quiet
    return start <= hour < end if start < end else hour >= start or hour < end


async def _send_one(hass: HomeAssistant, call: ServiceCall, phone: dict,
                    payload: dict) -> dict:
    since, error = time.time(), ""
    if phone["data"]:
        payload = {**payload, "data": phone["data"]}
    try:
        async with asyncio.timeout(SEND_S):
            await hass.services.async_call(
                "notify", phone["service"], payload, blocking=True,
                context=call.context)
    except TimeoutError:
        error = "Home Assistant did not say in time whether it went."
    except Exception as exc:  # noqa: BLE001 — the other phones still get it
        error = str(exc)[:200] or type(exc).__name__
    if error:
        _LOGGER.warning("a message for notify.%s did not go: %s",
                        phone["service"], error)
    return {"service": f"notify.{phone['service']}", "since": since,
            "until": time.time(), "error": error}


async def async_handle_notify(hass: HomeAssistant, call: ServiceCall) -> dict:
    """Send one message to the phones its kind goes to, one at a time, or
    hand it to the add-on to keep until its quiet hours end."""
    from homeassistant.util import dt as dt_util  # noqa: PLC0415

    kind = call.data["kind"]
    payload = {"message": call.data["message"]}
    if call.data["title"].strip():
        payload["title"] = call.data["title"].strip()
    phones, quiet = await hass.async_add_executor_job(
        read_route, hass.config.path(SHARED_DIR, STATUS_FILENAME), kind)
    # One that cannot be kept goes out now: late at night beats not at all.
    if phones and kind != "safety" and in_quiet(quiet, dt_util.now().hour) \
            and await hass.async_add_executor_job(
                write_notify_request, hass, "hold", kind, payload, {}):
        return {"held": True, "sent": [], "missed": []}
    went = [await _send_one(hass, call, phone, payload) for phone in phones]
    missed = [w["service"] for w in went if w["error"]]
    told = len(missed) == len(went) or (kind == "safety" and bool(missed))
    if told:
        await hass.services.async_call(
            "persistent_notification", "create", payload, blocking=True,
            context=call.context)
    if went:
        await hass.async_add_executor_job(
            write_notify_request, hass, "sent", kind, payload,
            {"went": went, "told": told})
    return {"held": False, "missed": missed,
            "sent": [w["service"] for w in went if not w["error"]]}
