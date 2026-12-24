"""Who worded the reason kept with an answer, and how a screen says so.

Decided from the request that brought it (`areas/status._note_by`), never from
the words. An answer from before this was kept has none, and says nobody.
"""
from __future__ import annotations

# A person's own words; words brAIn or Claude wrote and a person chose (an
# ending the chat offered, one given through the connector); and a run of
# brAIn's own that closed the row.
PERSON, CHOICE, BRAIN = KINDS = ("person", "choice", "brain")
# How a caller that knows better than its address says which.
HEADER = "X-Brain-Note"


def kept(words, by: str) -> dict:
    """A settled answer's fields for its reason. brAIn's own words go under
    `noted`, which only History reads: everything that learns from what the
    household said reads `note`, and nobody in the house said these."""
    words = str(words or "").strip()
    if by == BRAIN:
        return {"note": "", **({"noted": words} if words else {})}
    return {"note": words, **({"said_by": by} if words and by in KINDS else {})}


def quoted(words, by: str) -> str:
    """The reason as a line of a screen gives it."""
    words = str(words or "").strip()
    lead = {PERSON: "You said: ", CHOICE: "Noted: ", BRAIN: "Noted: "}.get(by, "")
    return f"{lead}“{words}”" if words else ""


def of(entry: dict) -> str:
    """`quoted`, for a settled answer."""
    if entry.get("noted"):
        return quoted(entry["noted"], BRAIN)
    return quoted(entry.get("note"), str(entry.get("said_by") or ""))
