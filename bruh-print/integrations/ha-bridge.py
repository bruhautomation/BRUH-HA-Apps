#!/usr/bin/env python3
"""Watches /config/.bruh_print/requests/ for JSON request files written by the
companion HA integration, forwards them to the panel, and writes a response
file back to /config/.bruh_print/responses/<id>.json.

Everything is forwarded rather than handled. The panel owns the printer — the
one-job-at-a-time lock, the roll bookkeeping, the history — and a second
process that could also open the USB endpoint would be a second answer to
"what is printing", which on a shared bulk endpoint is one label with another
label's raster in the middle of it.

The panel's own sentence is what comes back. A refusal here is usually the
useful kind ("the left roll holds Cryogenic Labels and this label is for
Chemical-Resistant Cryo Labels"), and reporting it as `panel answered HTTP
409` — which is what dropping the body does — turns a fixable mistake into a
mystery in an automation trace.
"""
from __future__ import annotations

import asyncio
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

SHARED = Path(os.environ.get("BRUH_PRINT_SHARED", "/config/.bruh_print"))
REQ_DIR = SHARED / "requests"
RES_DIR = SHARED / "responses"

PANEL_URL = f"http://127.0.0.1:{os.environ.get('BRUH_PRINT_PANEL_PORT', '8097')}"

POLL_INTERVAL = 0.4

# Request kind -> (method, path builder). A kind not in here is refused by
# name rather than forwarded blindly: an unknown path would come back as the
# panel's 404 page, which says nothing about which service was miscalled.
# A third element is fixed payload the route needs to do what the service
# says.
ROUTES: dict[str, Any] = {
    # `/api/quick` is the Quick tab's one route for type, look AND print,
    # and it only prints when told to. Forwarded bare, `print_text` was a
    # preview: a 200, a picture nobody saw, `printed: 0` and no label
    # (#783).
    "print_text": lambda p: ("POST", "/api/quick", {"print": True}),
    "print_template": lambda p: (
        "POST", f"/api/template/{_seg(p.get('template', ''))}/print"),
    "print_label": lambda p: ("POST", "/api/print"),
    # The service says that with no entry it is the most recent label, and
    # an empty path segment is a route the panel does not have.
    "reprint": lambda p: (
        "POST", f"/api/history/{_seg(p.get('entry') or 'latest')}/reprint"),
    "set_roll": lambda p: ("POST", f"/api/roll/{_seg(p.get('side', 'left'))}"),
    # Kept under its old name and pointed at the check label, which is
    # what "print one and look at it" now means: the ruler it used to
    # print was millimetre ticks inside the stock's own margin, and
    # both questions it answered — which measurement is which, and is
    # the printing where it should be — are answered by lining the roll
    # up and printing the frame. Renaming the service would turn an
    # automation written last week into a validation error, which is a
    # worse failure than a service whose name is one release behind
    # what it prints.
    "print_test": lambda p: ("POST", "/api/printer/check"),
    # Which label a text print lands on: the card's roll boxes and the
    # Quick tab's picker are two views of this one setting (#1174).
    "choose_label": lambda p: ("POST", "/api/quick/stock"),
    # The one read: what is loaded, what can be printed on it, and which
    # templates exist — so a voice request ("print a freezer label that
    # says chili") can name a stock and a template that are really there
    # instead of guessing and meeting the stock refusal.
    "get_status": lambda p: ("GET", "/api/state"),
}

# The kinds a caller asks for in order to get a label out. An answer to one
# of these that printed nothing must say why, whatever the route said.
PRINTS = frozenset({"print_text", "print_template", "print_label", "reprint",
                    "print_test"})

# A print job can take a while — a run of 200 labels is 200 form feeds and
# the printer takes them at its own pace — so the forward waits longer than
# an ordinary API call would. The integration's own timeout is longer again,
# because a timeout here still leaves the labels coming out — which is what
# the answer says, since "not answering" is an invitation to send it again.
TIMEOUT = 120

# The integration waits 150 seconds for an answer and then tells its caller
# the request failed. A request still here after that is one somebody has
# already been told did not print: printing it later is a label nobody is
# waiting for, or the second copy of one they asked for again.
REQUEST_MAX_AGE = 145


def _seg(value: object) -> str:
    """One path segment, quoted. A template name goes in a URL and template
    names are typed by people: a slash in one would otherwise reach a
    different route entirely."""
    return urllib.parse.quote(str(value or ""), safe="")


def _log(message: str) -> None:
    print(f"[ha-bridge {time.strftime('%H:%M:%S')}] {message}", flush=True)


def _outcome(kind: object, response: dict) -> str:
    """One line about an answered request: what was asked for, and the reason
    in the panel's words when it was refused."""
    line = f"{kind} -> ok={response.get('ok')}"
    if response.get("ok") is False:
        line += f": {response.get('error')}"
    return "".join(c if c.isprintable() else "?" for c in line)[:400]


def _write_response(request_id: str, payload: dict) -> None:
    # The scratch name embeds the response's own id — unique per request, so
    # two writers can never pick the same scratch file and lose one's bytes
    # into a name the other has already renamed away.
    tmp = RES_DIR / f".{request_id}.tmp"
    tmp.write_text(json.dumps(payload))
    tmp.replace(RES_DIR / f"{request_id}.json")


def summarise_state(state: dict) -> dict:
    """The panel's state trimmed to what a caller deciding what to print needs.

    The full payload carries the font catalog, the element catalog and
    thirty history rows; handed to a model or an automation that is a page
    of JSON to read past for three facts.
    """
    printer = state.get("printer") or {}
    stocks = state.get("stocks") or []
    loaded = {s.get("id") for s in stocks if isinstance(s, dict) and s.get("loaded")}
    return {
        "ok": True,
        "printer": printer.get("name") or printer.get("model") or "",
        "printer_error": state.get("printer_error") or "",
        # `remaining` is the panel's count down from what was loaded — an
        # estimate: nothing on a LabelWriter reports a real level.
        # With counting off, or on a roll nobody has counted, there is no
        # count to give; 0 would read as empty.
        "rolls": [{"side": r.get("side"), "stock": r.get("stock"),
                   **({"remaining": r.get("remaining")}
                      if r.get("counted")
                      and (state.get("settings") or {}).get("track_remaining", True)
                      else {})}
                  for r in state.get("rolls") or [] if isinstance(r, dict)
                  # A one-roll printer has no right bay to report on.
                  and not (printer and not printer.get("twin")
                           and r.get("side") == "right")],
        "loaded_stocks": [{"id": s.get("id"), "name": s.get("name"),
                           "side": s.get("loaded_side")}
                          for s in stocks if isinstance(s, dict) and s.get("loaded")],
        # What a text label with no stock named prints on.
        "text_prints_on": state.get("quick_stock") or "",
        # A template whose stock is not in the printer is refused; saying so
        # here saves the caller the refusal.
        "templates": [{"name": t.get("name"),
                       "fields": [f.get("key") for f in t.get("fields") or []
                                  if isinstance(f, dict)],
                       # The ones that may be left out.
                       "optional": [f.get("key") for f in t.get("fields") or []
                                    if isinstance(f, dict) and f.get("optional")],
                       "stock": t.get("stock"),
                       "stock_loaded": t.get("stock") in loaded}
                      for t in state.get("templates") or [] if isinstance(t, dict)],
        "recent": [{"id": h.get("id"), "title": h.get("title") or "",
                    "stock": h.get("stock"), "at": h.get("at")}
                   for h in (state.get("history") or [])[:5] if isinstance(h, dict)],
    }


def _forward(method: str, path: str, payload: dict) -> dict:
    body = json.dumps(payload).encode() if method != "GET" else None
    request = urllib.request.Request(
        f"{PANEL_URL}{path}", data=body, method=method,
        headers={"Content-Type": "application/json"})
    late = {"ok": False,
            "error": f"BRUH Print has not finished after {TIMEOUT} seconds. A "
                     f"long run is usually still printing, so look at the "
                     f"printer before sending this again."}
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = str(json.loads(exc.read().decode() or "{}").get("error", ""))
        except (ValueError, OSError, UnicodeDecodeError):
            detail = ""
        if detail:
            return {"ok": False, "error": detail}
        if exc.code == 404:
            return {"ok": False,
                    "error": f"BRUH Print's panel has no {path} route — is "
                             f"the add-on up to date?"}
        return {"ok": False,
                "error": f"The panel answered HTTP {exc.code} with no reason "
                         f"in it."}
    except TimeoutError:
        return late
    except (urllib.error.URLError, OSError) as exc:
        if isinstance(getattr(exc, "reason", None), TimeoutError):
            return late
        return {"ok": False, "error": f"The panel is not answering: {exc}"}


async def handle(request: dict) -> dict:
    kind = str(request.get("kind", ""))
    payload = request.get("payload") or {}
    route = ROUTES.get(kind)
    if route is None:
        return {"ok": False,
                "error": f"BRUH Print does not know how to do {kind!r}. "
                         f"Known: {', '.join(sorted(ROUTES))}."}
    method, path, *fixed = route(payload)
    if kind == "get_status":
        answer = await asyncio.to_thread(_forward, method, path, {})
        return answer if answer.get("ok") is False else summarise_state(answer)
    # Every service call is a print somebody asked for out loud, so it is
    # tagged as such: the history's `source` column is how you tell a label
    # you printed from one an automation printed at 3am.
    payload = {**payload, **(fixed[0] if fixed else {}), "source": f"ha:{kind}"}
    answer = await asyncio.to_thread(_forward, method, path, payload)
    return _explain_nothing_printed(kind, path, answer)


def _explain_nothing_printed(kind: str, path: str, answer: dict) -> dict:
    """`printed: 0` with no reason is a caller told nothing came out and
    nothing about why. Every panel route that prints answers `printed` >= 1
    or refuses, so a 200 without one is a route that did not print — said
    first, with whatever notes the panel gave kept after it, because those
    are about the label (a clipped column) rather than the missing print."""
    if (kind not in PRINTS or answer.get("ok") is False
            or (answer.get("printed") or 0) >= 1):
        return answer
    return {**answer, "printed": 0, "notes": [
        f"Nothing was printed: BRUH Print's {path} answered without sending "
        f"a label to the printer.", *(answer.get("notes") or [])]}


def _panel_is_up() -> bool:
    try:
        with urllib.request.urlopen(f"{PANEL_URL}/api/health", timeout=5):
            return True
    except (urllib.error.URLError, OSError):
        return False


async def wait_for_panel() -> None:
    """Leave the requests where they are until something can print them.

    run.sh starts this before the panel, and the panel takes a while to
    import on a small machine. A request answered in between was a refusal
    ("connection refused") about a panel a second away from listening.
    """
    said = False
    while not await asyncio.to_thread(_panel_is_up):
        if not said:
            _log("waiting for the panel")
            said = True
        await asyncio.sleep(1)


async def request_loop() -> None:
    REQ_DIR.mkdir(parents=True, exist_ok=True)
    RES_DIR.mkdir(parents=True, exist_ok=True)
    await wait_for_panel()
    while True:
        try:
            for path in sorted(REQ_DIR.glob("*.json")):
                try:
                    age = time.time() - path.stat().st_mtime
                    request = json.loads(path.read_text())
                except (json.JSONDecodeError, OSError):
                    path.unlink(missing_ok=True)
                    continue
                # Unlinked before the work, not after: a request that makes
                # the bridge fall over must not be retried forever on every
                # poll, printing a label each time it nearly works.
                path.unlink(missing_ok=True)
                request_id = str(request.get("id", ""))
                if not request_id:
                    continue
                if age > REQUEST_MAX_AGE:
                    _log(f"{request.get('kind')} dropped: asked for "
                         f"{round(age)}s ago, and nobody is waiting for it")
                    continue
                response = await handle(request)
                _write_response(request_id, response)
                _log(_outcome(request.get("kind"), response))
        except OSError as exc:
            _log(f"request loop error: {exc}")
        await asyncio.sleep(POLL_INTERVAL)


async def main() -> None:
    _log(f"BRUH Print HA bridge starting, panel at {PANEL_URL}")
    await request_loop()


if __name__ == "__main__":
    asyncio.run(main())
