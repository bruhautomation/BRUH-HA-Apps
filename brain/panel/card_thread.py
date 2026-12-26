"""The conversation kept on a card, as it is stored.

A pure module: `findings_store` keeps the thread on the row and writes it.
"""
from __future__ import annotations

import textclip

# A case's conversation (Morph's reply line): the person's words and brAIn's
# answers, newest last. Capped in turns and in each turn's length, because
# the row is rewritten on every store write and a thread is a few lines on
# a card, never a transcript.
MAX_TURNS = 12
MAX_TEXT = 600
WHO = ("you", "brain")
# What a person's turn keeps about how its reading went (`areas/kept_replies`):
# `own`, a signed-in person's own words; `doing`, brAIn had begun acting on
# them; `partly`, that it had once, before they were read again; `tries`, they
# were read again.
YOU_MARKS = ("own", "doing", "partly", "tries")
# ...and in words: how the card stood when they were typed, where, and the
# name brAIn's answer or notice calls them by.
YOU_WORDS = ("on", "via", "ref")


def clean(value) -> list[dict]:
    """A case's conversation as stored: the newest `MAX_TURNS` turns, each
    `{who, text, at}` with `who` one of `WHO`, plus a brAIn turn's optional
    `tell` — a change it handed to Morph's Tell
    (`{"kind": "dashboard"|"code", "text": ...}`) — and `unread`, on the one
    that says the reply above it was not read (`answers.unread_reply`), with
    `waiting` where brAIn will read it by itself. A person's turn keeps
    `YOU_MARKS` and `YOU_WORDS`."""
    if not isinstance(value, list):
        return []
    out: list[dict] = []
    for turn in value:
        if not isinstance(turn, dict) or turn.get("who") not in WHO:
            continue
        text = textclip.clip(" ".join(str(turn.get("text") or "").split()),
                             MAX_TEXT)
        if not text:
            continue
        at = turn.get("at")
        kept = {"who": turn["who"], "text": text,
                "at": int(at) if isinstance(at, (int, float))
                and not isinstance(at, bool) else 0}
        tell = turn.get("tell")
        if (turn["who"] == "brain" and isinstance(tell, dict)
                and tell.get("kind") in ("dashboard", "code")):
            words = textclip.clip(" ".join(str(tell.get("text") or "").split()),
                                  MAX_TEXT)
            if words:
                kept["tell"] = {"kind": tell["kind"], "text": words}
        if turn["who"] == "brain" and turn.get("unread") is True:
            kept["unread"] = True
            if turn.get("waiting") is True:
                kept["waiting"] = True
        if turn["who"] == "brain" and turn.get("ref"):
            kept["ref"] = str(turn["ref"])[:16]
        if turn["who"] == "you":
            kept.update({k: True for k in YOU_MARKS if turn.get(k) is True})
            kept.update({k: str(turn[k])[:16] for k in YOU_WORDS if turn.get(k)})
        out.append(kept)
    return out[-MAX_TURNS:]


def find_said(turns: list[dict], ref: str = "") -> int:
    """Where the reply called ``ref`` is, else the newest one, or -1."""
    return next((i for i in range(len(turns) - 1, -1, -1)
                 if turns[i]["who"] == "you"
                 and (not ref or turns[i].get("ref") == ref)), -1)


def answer_to(turns: list[dict], at: int) -> int:
    """Where brAIn's answer to the reply at ``at`` is, or its notice that there
    was none, or -1: the turn naming it, or the one after a reply with no
    name."""
    ref = turns[at].get("ref") if at >= 0 else ""
    return next((i for i in range(at + 1, len(turns))
                 if turns[i]["who"] == "brain" and (
                     turns[i].get("ref") == ref if ref else i == at + 1)), -1) \
        if at >= 0 else -1


__all__ = ["MAX_TEXT", "MAX_TURNS", "WHO", "YOU_MARKS", "YOU_WORDS", "clean",
           "find_said", "answer_to"]
