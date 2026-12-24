"""Whose run a conversation is, by brAIn's own fixed words at its start.

A background run says whose it is by claiming its session id
(`run_sources`), and that is the contract. This is for one whose claim is
missing: a run that died before its claim was written, or one older than the
ledger once kept. Unclaimed, it reads as a person's: listed in Chats, read
into the digests, kept in the archive.

Each opener is copied from the code that writes it (named beside it) and
matched from the first character of the first message, whole phrases only,
so nothing here judges how a person writes. Not here, on purpose: a prompt
wrapped round words a person typed and may carry on in the chat (Morph's Ask
line, `brain ask`, Design with brAIn). Change a prompt's first line and this
gets the new one as well; the old one stays, for the transcripts it is in.
"""
from __future__ import annotations

import re

_OPENERS = tuple((re.compile(pattern), source) for pattern, source in (
    # integrations/assist-worker-pool.py `local_time_line`, assist-listener.sh
    (r"\(Local time: [^\s()]+ \d{4}-\d\d-\d\d \d\d:\d\d [^\n()]+\)\n", "voice"),
    # the same two, replaying what was said to a session that is new
    (r"Previous conversation:\n(?:USER|ASSISTANT|SYSTEM|\?): ", "voice"),
    # integrations/assist-worker-pool.py, the reflection after a voice chat
    (r"From this smart-home voice conversation, extract", "memory"),
    # scripts/brain-memory-consolidate.sh
    (r"You maintain a small long-term memory file about one household for a "
     r"smart-home assistant\.\n", "memory"),
    # scripts/brain-learn.sh
    (r"You are studying one aspect of a home in order to LEARN it\. ", "study"),
    # morph/service/tell.py and learning.py
    (r"MORPH · a change request for this house's dashboard", "morph"),
    (r"MORPH · learning pass\.", "morph"),
    # bruh-bambu-studio panel/watch/judge.py: the look, and the empty plate
    (r"You are watching a Bambu Lab 3D printer for a failed print\. Look at "
     r"the pictures and say whether the print is going wrong\.\n", "automation"),
    (r"Picture 1 is the camera of a Bambu Lab 3D printer whose print finished",
     "automation"),
    # bright panel/director/claude_director.py: a show, and one effect
    (r"You are the lighting director for a home light show\. Design the show "
     r"for\s", "automation"),
    (r"You are a lighting designer\. Someone has described one effect they "
     r"want for\s", "automation"),
    # custom_components/brain/minecraft.py: a line, a job, a hello
    (r"You are [^\n]{1,80}?, this house's assistant, playing Minecraft with "
     r"the family \(in the game you appear as ", "automation"),
    (r"You are [^\n]{1,80}?, this house's assistant\. [^\n]{1,80}?, a grown-up "
     r"in the family, just joined the family's Minecraft world", "automation"),
))
# What `automation-listener.sh` (`task_memory_block`) puts in front of a task
# that asked for what brAIn knows; the task's own opener is a paragraph on.
_MEMORY_LEAD = "Known about this home:\n"


def source_of(first: str) -> str:
    """The face whose run opens like this, or "" for anybody's words.
    ``first`` is the first message with its lines kept."""
    first = str(first or "").strip()
    starts = [0]
    if first.startswith(_MEMORY_LEAD):
        starts += [m.end() for m in re.finditer(r"\n\n", first)]
    for pattern, source in _OPENERS:
        if any(pattern.match(first, at) for at in starts):
            return source
    return ""
