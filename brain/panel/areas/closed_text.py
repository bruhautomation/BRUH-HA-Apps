"""Text brAIn wrote, less what the household has closed.

A card, the brief, the weekly note and a conversation's note pass through
`cleaned` once each, as they are finished. It costs nothing unless a sentence
names a thing with something closed about it (`closed_matters.Closed`). Then
one short run is shown those sentences and the closed matters, says which
raise one again, and words them without it. A sentence it raised and could
not reword is left out. When the run gives no answer, code decides: a
sentence that says the closed report again is left out, any other stands.
"""
from __future__ import annotations

import asyncio
import html as htmllib
import logging
import time

import automation_writer
import closed_matters
import corrections
import decision_trail
import engine
import prompt_kit
import run_queue
import settings_store
import textclip

import areas.insights as insights_area
import areas.look_context as look_context_area
from areas.common import _FACTS_CTX, _NAMES, _claude, _record_usage
from areas.options import _answer

log = logging.getLogger("brain")

TIMEOUT_S = 60
# A press or a conversation is not kept waiting for a slot behind other runs.
WAIT_S = 70
MAX_SENTENCES = 40
MAX_MATTERS = 20

SYSTEM = prompt_kit.assemble(
    "You check a text the household is about to read against what they have "
    "closed: things they told brAIn are not a problem, asked it to stop "
    "raising, or put off.",
    inputs=("CLOSED lists each closed matter: what was reported, what they "
            "said, and when it opens again. SENTENCES lists the text's "
            "sentences in order, by number."),
    good=("For each sentence that raises a closed matter again, as a problem, "
          "a warning, a question or advice, in whatever words, `raises` is "
          "true and `rewrite` is the sentence without it, or \"\" when nothing "
          "else is left. A sentence that only makes sense after one of those "
          "(\"Replace it this week.\") raises it too."),
    example=("Closed: \"Shed door sensor battery is low\", reason given \"the "
             "shed is empty in winter\". \"The shed door sensor is down to 6% "
             "and the attic fan ran all night.\" → raises, rewrite \"The attic "
             "fan ran all night.\" \"The shed door was opened twice.\" → does "
             "not raise it: that is other news about the same thing."),
    rules="""\
- A matter closed about the whole of a thing is raised by any sentence that
  asks somebody to notice, check or fix that thing.
- Another fault of the same thing does not raise it, nor does a sentence
  about another device the closed matter happens to list: what a plug runs
  can fail while only the plug's Wi-Fi was closed.
- Where they gave a condition ("only while it is running"), it is closed
  only while that holds.
- A rewrite only leaves words out: no new fact, figure or name.""")

SCHEMA = {
    "type": "object",
    "properties": {"sentences": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "n": {"type": "integer", "description": "The sentence's number."},
            "raises": {"type": "boolean", "description":
                       "Whether it raises a closed matter again."},
            "rewrite": {"type": "string", "description":
                        "The sentence without the closed matter, or \"\"."}},
        "required": ["n", "raises", "rewrite"],
        "additionalProperties": False}}},
    "required": ["sentences"],
    "additionalProperties": False,
}


def closed_now(now: float | None = None, *,
               muted=None) -> closed_matters.Closed:
    """What is closed, over what the last checks pass knew of the house.
    ``muted`` is the muted rules to count as closing, all of them when None."""
    return closed_matters.Closed(
        time.time() if now is None else now, names=dict(_NAMES),
        named_in=insights_area._entities_named_in,
        entity_areas=_FACTS_CTX.get("entity_areas") or {},
        muted=settings_store.muted() if muted is None else muted,
        protected=automation_writer.protected_patterns(),
        reading=lambda eid: (look_context_area._READINGS.get(eid) or {}
                             ).get("state"))


def _prompt(sentences: list[str], matters: list[dict]) -> str:
    lines = ["CLOSED:"]
    for m in matters:
        what = ("everything about " + (", ".join(
            str((_NAMES.get(e) or {}).get("name") or e)
            for e in m["entities"][:4])) if m["whole"] else f"“{m['report']}”")
        lines.append(f"- {what}"
                     + (f". Reason given: {textclip.clip(m['said'], 300)}"
                        if m["said"] else "")
                     + f". Closed until: {m['ends']}.")
    return "\n".join([*lines, "", "SENTENCES:",
                      *(f"{i}. {s}" for i, s in enumerate(sentences, 1))])


async def _verdicts(sentences: list[str], matters: list[dict], source: str,
                    priority: int) -> dict[int, str] | None:
    """``{sentence index: its rewrite}`` for each one the run says raises a
    closed matter, or None when there was no answer."""
    if not engine.get_auth():
        return None
    try:
        result = await asyncio.wait_for(_claude(
            engine.run_claude, _prompt(sentences, matters), SYSTEM, "",
            TIMEOUT_S, 2, source, job="closed_text", schema=SCHEMA,
            priority=priority), WAIT_S)
        await asyncio.to_thread(_record_usage, result, "closed-text")
        rows = (_answer(result) or {}).get("sentences") \
            if result.get("ok") else None
    except Exception as exc:  # noqa: BLE001 — code decides then
        log.info("could not ask whether a text raises something closed: %s",
                 str(exc) or type(exc).__name__)
        return None
    if not isinstance(rows, list):
        return None
    return {int(r["n"]) - 1: str(r.get("rewrite") or "") for r in rows
            if isinstance(r, dict) and r.get("raises") is True
            and isinstance(r.get("n"), int) and 0 < r["n"] <= len(sentences)}


async def cleaned(texts: list[str], *, source: str,
                  priority: int = run_queue.SCHEDULED,
                  ask: bool = True) -> tuple[list[str], int]:
    """``texts`` without what the household has closed, and how many
    sentences were left out or reworded. Never raises: a text that could
    not be read against the answers is the text."""
    texts = [str(t or "") for t in texts]
    try:
        return await _cleaned(texts, source, priority, ask)
    except Exception as exc:  # noqa: BLE001 — a check on a text, not the text
        log.warning("could not read %s against what is closed: %s", source, exc)
        return texts, 0


async def _cleaned(texts, source, priority, ask):
    closed = await asyncio.to_thread(closed_now)
    if not closed.matters:
        return texts, 0

    def look():
        """The sentences of every paragraph that names something closed."""
        rows = []
        for t, text in enumerate(texts):
            spans = closed_matters.sentences(text)
            hits = {(a, z): closed.touching(text[a:z]) for a, z, _p in spans}
            paragraphs = {p for a, z, p in spans if hits[(a, z)]}
            rows += [{"text": t, "span": (a, z), "said": text[a:z].strip(),
                      "part": (t, p), "matters": hits[(a, z)]}
                     for a, z, p in spans if p in paragraphs]
        return rows

    rows = await asyncio.to_thread(look)
    if not rows:
        return texts, 0
    shown, matters = rows[:MAX_SENTENCES], []
    for m in (m for r in shown for m in r["matters"]):
        if m not in matters and len(matters) < MAX_MATTERS:
            matters.append(m)
    said = await _verdicts([r["said"] for r in shown], matters, source,
                           priority) if ask else None
    changes: dict[int, dict] = {}
    gone, after, before = 0, None, []
    for i, row in enumerate(rows):
        if said is None or i >= len(shown) \
                or any(m not in matters for m in row["matters"]):
            # Not asked about, or no answer: code decides.
            raised = any(closed.restates(row["said"], m)
                         and not corrections.conditional(m["said"])
                         and not closed.says_more(row["said"], m)
                         for m in row["matters"])
            new = ""
        else:
            # A sentence that names nothing closed is only ever the rest of
            # the one before it, and one that names a thing stands alone.
            raised = i in said and bool(row["matters"] or (
                after == row["part"]
                and closed.follows(row["said"], before)
                and not insights_area._entities_named_in(row["said"])))
            # A table's row goes whole: a sentence is no row.
            new = await asyncio.to_thread(
                closed.honest, said.get(i, ""), row["said"]) \
                if raised and not row["said"].startswith("|") else ""
            if raised and not new and any(
                    closed.says_more(row["said"], m) for m in row["matters"]):
                raised = False      # another fault is in it: it stays whole
        after = row["part"] if raised else None
        before = (row["matters"] or before) if raised else []
        if not raised:
            continue
        gone += 1
        changes.setdefault(row["text"], {})[row["span"]] = new
        for m in row["matters"][:1]:
            decision_trail.note(
                "dedupe", (m["entities"] or [""])[0],
                "you had closed this, so brAIn left it out of a text",
                check=m["check"].removeprefix("check:"), text=row["said"])
    out = [closed_matters.without(t, changes[i]) if i in changes else t
           for i, t in enumerate(texts)]
    if gone:
        log.info("%s: left out %d sentence(s) about what is closed", source, gone)
    return out, gone


# What a card says when all it had to say was closed.
NOTHING_ELSE = "Nothing new here beyond what you have already closed."
# Why a brief or a weekly note was not sent, for the same reason.
ALL_CLOSED = "it was all about something you have closed"


async def clean_card(card: dict, *, title: str, priority: int) -> dict:
    """A finished card less what is closed: its title, summary, step, tiles,
    what it learned and the prose of its page. ``title`` is the card's own
    subject, for one whose headline was the closed thing."""
    html, prose = closed_matters.prose(str(card.get("html") or ""))
    tiles = [h for h in card.get("highlights") or [] if isinstance(h, dict)]
    learned = [str(x) for x in card.get("learned") or []]
    texts = [str(card.get("title") or ""), str(card.get("summary") or ""),
             str(card.get("next") or ""),
             *(" ".join(str(h.get(k) or "") for k in
                        ("label", "value", "delta")) for h in tiles),
             *learned, *(words for _i, words in prose)]
    out, gone = await cleaned(texts, source="card", priority=priority)
    if not gone:
        return card
    at = 3 + len(tiles)
    facts, page = out[at:at + len(learned)], out[at + len(learned):]
    for (i, was), now in zip(prose, page):
        if now != was:
            html[i] = htmllib.escape(now, quote=False)
    card = {**card, "title": out[0][:120] or title,
            "summary": out[1] or NOTHING_ELSE, "html": "".join(html),
            # A tile is one thing: its figure means nothing half said.
            "highlights": [h for h, was, now in zip(tiles, texts[3:at], out[3:at])
                           if now == was],
            "learned": [f for f in facts if f]}
    if card.get("next") and out[2]:
        card["next"] = out[2]
    else:
        card.pop("next", None)
    if not out[0] or not out[1]:
        # What it judged was the closed thing.
        card["verdict"] = None
    if not out[1]:
        # Nothing left to say: a line in Reports, not a card of its own.
        card["quiet"] = True
    return card


__all__ = ["cleaned", "clean_card", "closed_now"]
