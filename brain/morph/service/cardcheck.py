"""The cards a request changed, looked at the way a phone draws them.

A change can be exactly what was asked and still leave a button nobody can
hit or a name that ends in "…", and what brAIn says it did never says so.
So before a request is said to be done, brAIn's panel draws the dashboard
once at a phone's width and measures the cards it touched by Morph's own
rules (util.js `cardFaults`, the ones a house's cards are held to every day),
and what does not hold up goes back to brAIn ONCE (`tell._look`). What is
still wrong after that is said, never passed over.

It measures a card as it stands on the page, closed. A card this preview
cannot draw (Home Assistant's own, or one another add-on installed) is not
measured, and nothing is said about it.
"""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path

import aiohttp

import cardrepair
import gitrepo
import learning
import paths
import store
from dashdiff import _cards

log = logging.getLogger("morph.cardcheck")

PANEL_URL = os.environ.get("BRAIN_PANEL_URL", "http://127.0.0.1:8099")
ASK_S = 180
REPAIR_S = 600
MAX_CARDS = 12
SAID = 3
# What the second request asks for, as the action gate reads it: a card, and
# nothing in the house.
WORDS = "Make the changed cards hold up on a phone"

SCHEMA = {
    "type": "object", "additionalProperties": False, "properties": {
        "left": {"type": "string",
                 "description": "Only when you left one of the measured things as it is: one sentence a "
                                "person reads, saying why."}}}


def _elements(cfg) -> set[str]:
    """Every custom element a card's config names, however deep."""
    if isinstance(cfg, list):
        return {t for x in cfg for t in _elements(x)}
    if not isinstance(cfg, dict):
        return set()
    own = str(cfg.get("type") or "")
    return ({own.removeprefix("custom:")} if own.startswith("custom:") else set()) \
        | {t for v in cfg.values() for t in _elements(v)}


def touched(target: dict, base: str) -> dict[str, str]:
    """What the files changed since ``base`` did to cards that are on the
    page now: id → the card's words. The card the request was about, every
    new or changed one, and every one whose code changed."""
    files = [Path(f) for f in gitrepo.pending()]
    code = {f.name for f in files if f.parts[0] == "cards"}
    types = {f"morph-type-{f.stem}" for f in files if f.parts[0] == "types"}
    if not (code or types or any(f.parts[0] in ("frontend", paths.DASHBOARD.name) for f in files)):
        return {}
    was = _cards(store.load_text(gitrepo.file_at(base, paths.DASHBOARD.name) or "")[0])
    files_of: dict[str, str] = {}

    def theirs(card: dict) -> bool:
        for tag in _elements(card.get("card")):
            if tag not in files_of:
                f = learning.phone_card_file("", tag)
                files_of[tag] = f.name if f else ""
            if tag in types or files_of[tag] in code:
                return True
        return False

    held = target.get("id") if target.get("kind") == "card" else None
    now = _cards(store.read()[0])
    out = {cid: words for cid, (words, _, card) in sorted(now.items(), key=lambda kv: kv[0] != held)
           if cid == held or cid not in was or was[cid][2] != card or theirs(card)}
    return dict(list(out.items())[:MAX_CARDS])


async def measure(ids) -> dict[str, list[dict]] | None:
    """What a phone cuts off or makes too small on each of these cards, for
    the ones that could be measured; None when nothing could be."""
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=ASK_S)) as session, \
                session.post(f"{PANEL_URL.rstrip('/')}/api/morph/card-faults", json={"cards": list(ids)}) as resp:
            got = await resp.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, OSError, ValueError) as exc:
        log.warning("could not measure the changed cards: %s", exc)
        return None
    cards = got.get("cards") if isinstance(got, dict) else None
    if not isinstance(cards, dict):
        log.warning("could not measure the changed cards: %s", got.get("error") if isinstance(got, dict) else got)
        return None
    return {cid: learning.clean_faults(rows) for cid, rows in cards.items()}


def said(wrong: dict[str, list[dict]], names: dict[str, str], still: str = "") -> str:
    """The cards that do not hold up, in the household's words."""
    rows = [f"the card “{names.get(cid) or 'this one'}” {still}{cardrepair.faults_said(faults)}"
            for cid, faults in wrong.items()]
    more = len(rows) - SAID
    return "; ".join(rows[:SAID]) + (f"; and {more} more card{'' if more == 1 else 's'}" if more > 0 else "")


def prompt(state: dict, summary: str, wrong: dict[str, list[dict]], names: dict[str, str], rules: list[str]) -> str:
    """One more go at a change that does not hold up on a phone."""
    now = _cards(store.read()[0])
    lines = ["MORPH · one more look at a change you just made to this house's dashboard (Morph, in /config/morph).", "",
             "Change files under /config/morph and nothing else: nothing in Home Assistant, nothing in the house.", "",
             f"What was asked: “{state['text']}”", f"What you said you did: {summary or '(nothing)'}",
             f"What changed: {', '.join([f for f in gitrepo.pending() if '/.base' not in f][:12])}", "",
             "Morph then drew the page at a phone's width (390px) and measured the cards that change touched. This",
             "does not hold up there:"]
    for cid, faults in wrong.items():
        card = now[cid][2] if cid in now else {}
        code = sorted({f"cards/{f.name}" for t in _elements(card.get("card")) if (f := learning.phone_card_file("", t))}
                      | {f"types/{m.group(1)}" for t in _elements(card.get("card")) if (m := re.match(r"morph-type-(.+)", t))})
        lines += [f"- {names.get(cid) or cid} ({cid} in dashboard.yaml{', drawn by ' + ', '.join(code) if code else ''}):",
                  *(f"  - {x}" for x in learning.fault_lines(faults))]
    return "\n".join([*lines, "",
                      "Put each of these right, and only these, keeping what was asked for and what you made of it.",
                      "Morph measures the same cards again when you answer. The rules are in /config/morph/AGENTS.md",
                      "(“Custom card code”). Leave one as it is, and say why in `left`, when the only way out is to",
                      "shorten a name the household chose, to go back on what was asked, or to change Morph's own",
                      "code in frontend/ that this change had not touched.", "", *rules])
