"""What `sensor.bruh_browser_status` and `binary_sensor.bruh_browser_waiting_on_you`
read, with no Home Assistant import.

BRUH Browser has no integration of its own; brAIn's calls its errand list
(`GET /api/tasks`, the bearer token in `/config/.bruh_browser/api_token`,
the same token and route brAIn's `browser_status` tool uses) and turns the
rows into one word and four facts. Read-only: nothing here starts, answers,
approves or stops an errand.

**Only a status, a time, a count, a yes/no, and the last errand's title,
store and outcome leave this module** (#1270: "done, 46 steps" said nothing
of what the errand was). From BRUH Browser 0.4.4 a row carries its own
`title` (what was asked, in the household's words) and `summary` (the item
or finding and the total, or how it ended), each one line the add-on already
cut and cleared of links, e-mail addresses and long numbers (its
`tasks.tidy`); they are taken (#1953) after the same shape check here, and
`ended`/`ended_reason` (a code and a sentence from its fixed table) say how
an errand that did not finish ended (#1956). For an older add-on, whose rows
lack them, the title and the result sentence are built here
from the row's typed fields (`kind`, `purchase`, `history`, `state`,
`setup_step`, the cart's item count, `order_placed`, `declined`,
`profile_saved`), never copied from text: an errand's own words can hold an
address, and its report, its `error` and the question it waits on are the
model's prose after reading shop pages, which can hold an order number or an
account name. The store is the one string taken from the errand (the
cart's or the saved profile's), cut to one short line of at most four words and
dropped when it has the shape of a link, an e-mail address, a masked card or
a long number (`/`, `@`, `:`, `*`, four digits in a row). That is a shape
check, not a guarantee: a short name-like string the model wrote into the
store field still passes. The words, the cart's
items and total, the report, the order number and every address are never
copied into an attribute: they are the household's shopping, and a state
attribute is readable by every dashboard and log.

States: `needs_you` when any errand waits on a person, else `running`
(running or queued), else the latest finished errand's `done`, `failed` or
`stopped` for `ENDED_SHOWN_S` after it ended (#1956: a stopped, timed-out or
restart-dropped errand read as `idle`), else `idle`. How it ended is never
lost with the state: the `last_*` attributes keep it until another errand
ends. A state held for as long as the errand is stored came back as a new
change after every restart. A cart BRUH Browser found but cannot buy
(`found_cart` / `not_buyable`, no `cart`) is findings only: never "ready for
your approval". `unknown` with a `reason` when the add-on cannot be asked,
never the last answer.
"""
from __future__ import annotations

import re
import time
import unicodedata
from datetime import datetime, timezone

STATES = ("idle", "running", "needs_you", "done", "failed", "stopped", "unknown")
BROWSER_SLUG = "bruh-browser"
BROWSER_NAME = "BRUH Browser"
BROWSER_PORT = 8105
TOKEN_DIR = ".bruh_browser"
TOKEN_FILENAME = "api_token"
FINISHED = ("done", "failed", "stopped")
# How long an errand's ending is the state; after that nothing is going on.
ENDED_SHOWN_S = 3600
STORE_CHARS = 32
STORE_WORDS = 4
# Characters a store's name never needs and a link, an e-mail address, a
# masked card or a "key: value" line always has.
NOT_IN_A_STORE = set("/@:\\<>{}[]|=?#*$,")
# Four digits in a row: a phone number, a street number, an order or card
# number. A store's name ("7-Eleven", "Store 24") never needs them.
_LONG_NUMBER = re.compile(r"\d{4}")
# The row's own words as BRUH Browser cut them; checked again here for the
# shape of a link, an e-mail address or a long number (an order, a card).
TITLE_CHARS = 60
SUMMARY_CHARS = 200
_NOT_WORDS = re.compile(r"@|://|www\.|\d{5}", re.IGNORECASE)
# How an errand that did not finish ended. BRUH Browser writes the code from
# its own fixed table (`tasks._ended`), so it is taken by its shape: a copy of
# that table here turns every ending added there since into nothing.
ENDING_CHARS = 32
_ENDING_CODE = re.compile(r"[a-z]+(?:_[a-z]+)*")


def is_browser_addon(row: dict) -> bool:
    slug = str(row.get("slug") or "")
    name = str(row.get("name") or "").strip().lower()
    return ((slug == BROWSER_SLUG or slug.endswith("_" + BROWSER_SLUG))
            and (not name or name == BROWSER_NAME.lower()))


def base_url(addons: dict | None) -> tuple[str | None, str]:
    """`(the add-on's base URL, "")` or `(None, why)` from Home Assistant's
    list of add-ons (slug -> info)."""
    rows = [r for r in (addons or {}).values() if isinstance(r, dict)]
    row = next((r for r in rows if is_browser_addon(r)), None)
    if row is None:
        return None, "BRUH Browser is not installed"
    if row.get("state") != "started":
        return None, "BRUH Browser is not running"
    host = str(row.get("hostname") or row["slug"]).replace("_", "-")
    return f"http://{host}:{BROWSER_PORT}", ""


def _iso(value) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def store_name(row: dict) -> str | None:
    """The store the errand was at: the cart's, else the profile it saved.
    One short line, or None when there is none or it does not look like a
    name (a link, an address, a long sentence)."""
    for holder in (row.get("cart"), row.get("profile_saved")):
        if not isinstance(holder, dict) or not isinstance(holder.get("store"), str):
            continue
        text = unicodedata.normalize("NFKC", holder["store"])
        text = " ".join("".join(ch for ch in text
                                if not unicodedata.category(ch).startswith("C")).split())
        if (not text or len(text) > STORE_CHARS
                or len(text.split()) > STORE_WORDS
                or NOT_IN_A_STORE & set(text) or _LONG_NUMBER.search(text)):
            return None
        return text
    return None


def _line(value, limit: int) -> str | None:
    """One line of the row's own words, or None when it is not there or has
    the shape of a link, an e-mail address or a long number."""
    if not isinstance(value, str):
        return None
    text = unicodedata.normalize("NFKC", value)
    text = " ".join("".join(ch for ch in text
                            if not unicodedata.category(ch).startswith("C")).split())
    if not text or len(text) > limit or _NOT_WORDS.search(text):
        return None
    return text


def findings_only(row: dict) -> bool:
    """A cart BRUH Browser found but cannot buy: nothing to approve."""
    return not isinstance(row.get("cart"), dict) and bool(
        row.get("not_buyable") or isinstance(row.get("found_cart"), dict))


def _items(row: dict) -> int:
    cart = row.get("cart")
    items = cart.get("items") if isinstance(cart, dict) else None
    return len(items) if isinstance(items, list) else 0


def title(row: dict) -> str:
    """The errand in the person's words (the row's `title`), else what kind
    of errand it was, from its typed fields alone."""
    own = _line(row.get("title"), TITLE_CHARS)
    if own:
        return own
    if row.get("kind") == "test":
        return "Setup test"
    if row.get("purchase"):
        return "Purchase"
    if row.get("history"):
        return "Order history"
    if _items(row):
        return "Shopping cart"
    return "Web errand"


def result(row: dict) -> str:
    """How it ended, in one sentence: the row's own `summary`, else its
    `ended_reason`, else one built from typed fields — never the errand's
    report or error, which are prose read off shop pages."""
    own = _line(row.get("summary"), SUMMARY_CHARS)
    if own:
        return own
    state = row.get("state")
    if state in ("stopped", "failed") and _ending(row):
        reason = _line(row.get("ended_reason"), SUMMARY_CHARS)
        if reason:
            return reason
    if findings_only(row):
        return ("It found a cart BRUH Browser cannot buy; buying it is up to you. "
                "Nothing was bought.")
    if state == "stopped":
        return "It was stopped before it finished."
    if state == "failed":
        step = row.get("setup_step")
        if isinstance(step, int) and not isinstance(step, bool) and 1 <= step <= 5:
            return f"It could not finish; setup step {step} in BRUH Browser needs redoing."
        return "It could not finish; BRUH Browser says why."
    if row.get("kind") == "test":
        return "The setup test passed."
    if row.get("purchase"):
        return ("The order was placed." if row.get("order_placed") is True
                else "It finished without placing the order.")
    if row.get("history"):
        return ("It read the order history and saved what you usually buy."
                if isinstance(row.get("profile_saved"), dict)
                else "It read the order history but saved nothing.")
    count = _items(row)
    if count:
        things = f"{count} item" + ("" if count == 1 else "s")
        if row.get("declined"):
            return f"You declined the cart of {things}; nothing was bought."
        return f"A cart of {things} is ready for your approval; nothing was bought."
    return "It finished; the report is in BRUH Browser."


def _ending(row: dict) -> str | None:
    code = row.get("ended")
    if (isinstance(code, str) and len(code) <= ENDING_CHARS
            and _ENDING_CODE.fullmatch(code)):
        return code
    return None


def _when(row: dict) -> float:
    for key in ("finished_at", "updated_at", "queued_at", "created_at"):
        value = row.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
            return float(value)
    return 0.0


def _just_ended(row: dict, now: float) -> bool:
    """Whether it ended within `ENDED_SHOWN_S` of now, on either side: a
    clock set right after a start can stand before the errand's own time. A
    row with no time at all is an old one."""
    return abs(now - _when(row)) < ENDED_SHOWN_S


def derive(rows, now: float | None = None) -> tuple[str, dict]:
    """`(state, attributes)` from the errand list. Never raises."""
    now = time.time() if now is None else now
    rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    active = [r for r in rows if r.get("state") in ("running", "queued")]
    waiting = [r for r in rows if r.get("state") == "needs_you"]
    done = [r for r in rows if r.get("state") in FINISHED]
    last = max(done, key=_when, default=None)
    if waiting:
        state = "needs_you"
    elif active:
        state = "running"
    elif last and _just_ended(last, now):
        state = last["state"]
    else:
        state = "idle"
    steps = last.get("steps") if last else None
    attrs = {
        "waiting_on_you": bool(waiting),
        "errands_waiting_on_you": len(waiting),
        "errands_running": len(active),
        "last_result": last.get("state") if last else None,
        "last_finished_at": _iso(last.get("finished_at")) if last else None,
        "last_steps": steps if isinstance(steps, int)
        and not isinstance(steps, bool) and steps >= 0 else None,
        "last_bought": bool(last and last.get("purchase")
                            and last.get("state") == "done"
                            and last.get("order_placed") is True) if last else None,
        "last_title": title(last) if last else None,
        "last_store": store_name(last) if last else None,
        "last_summary": result(last) if last else None,
        # How it ended when it did not finish: a code and BRUH Browser's
        # own fixed sentence for it (#1956).
        "last_ended": _ending(last) if last else None,
        # A cart it found but cannot buy is findings, never for approval.
        "last_findings_only": findings_only(last) if last else None,
    }
    return state, attrs


def unknown(reason: str) -> tuple[str, dict]:
    return "unknown", {"reason": reason, "waiting_on_you": None,
                       "errands_waiting_on_you": None, "errands_running": None,
                       "last_result": None, "last_finished_at": None,
                       "last_steps": None, "last_bought": None,
                       "last_title": None, "last_store": None, "last_summary": None,
                       "last_ended": None, "last_findings_only": None}


__all__ = ["STATES", "base_url", "derive", "findings_only", "unknown"]
