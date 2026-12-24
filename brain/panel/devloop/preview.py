"""What a page brAIn photographs can be asked about itself.

A page answers through functions it puts on its window: which card an id is
(`__harnessReveal`), whether a question to Home Assistant is still out
(`__harnessIdle`), and what a phone would cut off or make too small on a
card (`__harnessFaults`). brAIn's own preview page has all three
(`harness.py`), and a page with none of them is photographed as it is.
"""
from __future__ import annotations

import json
import re
import time

NAV_TIMEOUT_S = 25
FOCUS_ID_RE = re.compile(r"^[A-Za-z0-9_.:@-]{1,120}$")
# How long a picture waits for the questions a card has put to Home Assistant
# (a chart's history) — bounded, so one that never answers costs this much.
ANSWERS_MAX_S = 12


# A page that can draw what is not on it yet (the harness's Morph, whose
# folded rooms carry no tiles) says so with `window.__harnessReveal(id)`:
# it unfolds what holds the id and answers the id the page keys it with.
_REVEAL_JS = r"""
(async (id) => {
  const reveal = window.__harnessReveal;
  if (typeof reveal !== "function") return id;
  try { const got = await reveal(id); return typeof got === "string" && got ? got : id; }
  catch (e) { return id; }
})
"""


# A page that puts questions to Home Assistant (the harness: every chart's
# history, a sparkline's statistics) says when none is out with
# `window.__harnessIdle(ms)`. Without it, a picture taken as a room unfolds
# has charts with no lines, because their questions had only just been asked.
_ANSWERS_JS = r"""
(async (ms) => {
  const idle = window.__harnessIdle;
  if (typeof idle !== "function") return 0;
  try { return await idle(ms); } catch (e) { return 0; }
})
"""


async def answers(cdp, session: str) -> None:
    """Wait for the page's open questions, out of ONE budget per picture
    (`ANSWERS_MAX_S` spread over every call), so a question that never
    comes back costs the bound once and not at every step."""
    left = cdp.answers_left.get(session, ANSWERS_MAX_S)
    if left <= 0:
        return
    began = time.monotonic()
    try:
        await cdp.call("Runtime.evaluate", {
            "expression": f"({_ANSWERS_JS})({int(left * 1000)})",
            "awaitPromise": True, "returnByValue": True}, session, timeout=left + 8)
    except Exception:  # noqa: BLE001 — a page that cannot say is photographed as it is
        pass
    cdp.answers_left[session] = left - (time.monotonic() - began)


async def reveal(cdp, session: str, focus: dict) -> None:
    res = await cdp.call("Runtime.evaluate", {
        "expression": f"({_REVEAL_JS})({json.dumps(str(focus['id']))})",
        "awaitPromise": True, "returnByValue": True}, session, timeout=NAV_TIMEOUT_S)
    got = (res.get("result") or {}).get("value")
    if isinstance(got, str) and FOCUS_ID_RE.match(got):
        focus["found"] = got


# What Morph's own measure (util.js `cardFaults`) finds on each card named.
_FAULTS_JS = r"""
((ids) => {
  const faults = window.__harnessFaults;
  if (typeof faults !== "function") return {};
  try { return faults(ids) || {}; } catch (e) { return {}; }
})
"""


async def card_faults(cdp, session: str, ids) -> dict[str, list[dict]]:
    """Per card of ``ids`` the page drew whole, what a finger or a reader
    would trip on: ``{k, t, w?, h?, px?}`` as `cardFaults` says it. A card
    that is not on the page, or that stands in for one this page cannot
    draw, is left out: nothing was measured on it."""
    if not ids:
        return {}
    res = await cdp.call("Runtime.evaluate", {
        "expression": f"({_FAULTS_JS})({json.dumps([str(i) for i in ids])})",
        "returnByValue": True}, session, timeout=NAV_TIMEOUT_S)
    got = (res.get("result") or {}).get("value")
    out = {}
    for cid, rows in got.items() if isinstance(got, dict) else ():
        out[cid] = [{"k": str(r.get("k") or ""), "t": str(r.get("t") or "")[:60],
                     **{n: r[n] for n in ("w", "h", "px") if isinstance(r.get(n), (int, float))}}
                    for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    return out
