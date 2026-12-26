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
# `own`, a person's own words by a door only a person has; `doing`, brAIn
# had begun acting on them; `tries`, they were read again; `kept`, set aside
# unread and overtaken by the next reply, which is read with them.
YOU_MARKS = ("own", "doing", "tries", "kept")
# ...and in words: how the card stood when they were typed, and where.
YOU_WORDS = ("on", "via")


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
        if turn["who"] == "you":
            kept.update({k: True for k in YOU_MARKS if turn.get(k) is True})
            kept.update({k: str(turn[k])[:16] for k in YOU_WORDS if turn.get(k)})
        out.append(kept)
    return out[-MAX_TURNS:]


def last_said(turns: list[dict], text: str = "") -> int:
    """Where the newest reply is (the one saying ``text``, when given), or -1."""
    want = " ".join(str(text or "").split())
    return next((i for i in range(len(turns) - 1, -1, -1)
                 if turns[i]["who"] == "you" and (not want or turns[i]["text"]
                 == textclip.clip(want, MAX_TEXT))), -1)


def words_at(turns: list[dict], at: int) -> str:
    """The reply at ``at``, after the ones before it that were set aside
    unread and overtaken by it (`kept`): one message, in the order typed."""
    said = [turns[at]["text"]]
    while at > 0 and turns[at - 1]["who"] == "you" and turns[at - 1].get("kept"):
        at -= 1
        said.insert(0, turns[at]["text"])
    return " ".join(s if s[-1] in ".!?" else s + "." for s in said[:-1]) \
        + (" " if said[1:] else "") + said[-1]


__all__ = ["MAX_TEXT", "MAX_TURNS", "WHO", "YOU_MARKS", "YOU_WORDS", "clean",
           "last_said", "words_at"]
