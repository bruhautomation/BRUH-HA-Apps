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


def clean(value) -> list[dict]:
    """A case's conversation as stored: the newest `MAX_TURNS` turns, each
    `{who, text, at}` with `who` one of `WHO`, plus a brAIn turn's optional
    `tell` — a change it handed to Morph's Tell
    (`{"kind": "dashboard"|"code", "text": ...}`) — and `unread`, on the one
    that says the reply above it was not read (`answers.unread_reply`)."""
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
        out.append(kept)
    return out[-MAX_TURNS:]


__all__ = ["MAX_TEXT", "MAX_TURNS", "WHO", "clean"]
