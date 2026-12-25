"""Claude Code's own conversation store, read from the outside.

The chat terminal and the classic terminal are two front ends onto one
Claude Code. What makes them genuinely interchangeable rather than merely
adjacent is this file: Claude Code writes every conversation to
``~/.claude/projects/<escaped working directory>/<session id>.jsonl``, in
the same message shapes it streams, so the panel can

  * list the conversations that exist — whichever face started them, and
  * replay one into the chat pane, so switching over shows the conversation
    instead of an empty box with a promise attached.

We never EDIT anything in this directory. It belongs to the CLI: the CLI
decides what a conversation is, when it is written and when it is pruned,
and a panel that started editing those files would be a second writer to
the one thing that must have exactly one. The single mutation offered is
``delete`` — a person removing a whole conversation on purpose — and it is
a *move* into a trash directory of ours, never a write into a file: the
CLI treats a missing session like one it pruned itself, and the move is
what makes the toast's Undo honest rather than hopeful.

Two things here are inference rather than contract, and both fail soft:

* **The directory name.** It is the working directory with every character
  outside ``[A-Za-z0-9]`` replaced by ``-``. Derived, not published — so if
  the computed name does not exist we go looking for a directory whose
  sessions say they ran in the right place, and if that fails too the
  listing is simply empty.
* **Which entry is the title.** The first genuine user message. The file
  also carries interruptions, tool results and injected notices as
  ``user`` entries, so those are filtered; a conversation whose title
  cannot be found is listed by its id rather than dropped.

*Who started it* is deliberately neither: the CLI does not record it, and
reading it back out of the prompt text would be inference that breaks the
day somebody rewords a prompt. It comes from ``run_sources`` instead, where
every background caller claims its own session id before running.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import shutil
import time
from pathlib import Path
from stat import S_ISDIR, S_ISREG

import categories
import chat_pictures
import machine_openers
import run_sources
import textclip

# Where the CLI keeps its state. Same env var the add-on exports for every
# other Claude path, with the CLI's own default behind it.
CONFIG_DIR = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(
    os.environ.get("BRAIN_HOME", "/data/home"), ".claude")

MAX_TITLE_CHARS = 120
# How far into a transcript to look for the first real user message before
# giving up. Some conversations open with a long injected context block.
TITLE_SCAN_LINES = 400
# A replayed conversation is a scrollback, not the context — the CLI still
# holds the whole thing. Newest N events, so a month-long session opens
# instantly instead of pushing 10 MB into a browser.
REPLAY_EVENTS = 400
# What a conversation IS: the things a person said and the things Claude said
# back. Tool calls are how it got there, and on a working session there are
# roughly ten of them for every sentence — see _budget.
SPEECH = ("user", "text", "thinking")

# What the page says where Claude Code summed a conversation up, live
# (`chat_session`) and read back here.
COMPACTED = ("Claude Code summed up the conversation so far, to make room "
             "for more.")
# How far back to read before budgeting. Bounded so a 10 MB transcript can't
# be held in memory whole on a Pi; comfortably more than REPLAY_EVENTS can
# spend, so the budget is what decides what you see, not this.
MAX_SCAN_EVENTS = 5000
# The display clip for TOOL traffic only — a tool's input and its result
# are working, not the conversation, and a 10 MB log pushed into a browser
# is a cost. What a person said and what Claude said back are never cut
# here (`_speech`): a request another add-on hands brAIn ends with the
# person's own words after pages of context, and cutting the turn at this
# number put the one sentence that was the point of the conversation off
# the screen for good. The panel folds a long turn behind a press instead.
MAX_TEXT = 4000
# How many sessions a filtered listing will look at before giving up. Only
# reached when the filter is rejecting nearly everything, which is exactly
# the case that must stay bounded.
MAX_FILTER_SCAN = 400
# How many sessions an UNFILTERED listing stats and tail-reads before
# sorting. More than the page needs on purpose: the scan is ordered by
# mtime, which the CLI bumps on a mere resume (see _last_activity), so a
# margin keeps a browsed-but-idle conversation from squeezing a genuinely
# newer one out of the scan before the honest sort happens.
LIST_SCAN = 120
# How far into a transcript's tail to look for the newest timestamped entry.
# The untimestamped housekeeping lines at the end are small; the sized ones
# (user/assistant) all carry a timestamp, so this is generous.
TAIL_BYTES = 16384

# Entries that are user-shaped but are not something a person typed.
_NOT_A_PROMPT = (
    "[Request interrupted",
    "<system-reminder>",
    "Caveat: The messages below",
    "<command-name>",
    "<local-command-stdout>",
    "<task-notification>",
)

# User-shaped entries the CLI writes ITSELF, into the person's half of the
# conversation: a background task (a backgrounded shell, a sub-agent)
# finishing, and the reminders it injects. The tag is what says which, and
# nothing else does — such an entry carries no isMeta. Rendered as a bubble
# they read as something the person typed: four kilobytes of raw XML with
# escaped newlines, which is what a walkthrough found in a real chat.
_INJECTED = {
    "<task-notification>": "task",
    "<system-reminder>": "reminder",
}
# A one-line heading, never the body: the row is collapsed and the summary
# is what it says while it is.
MAX_INJECTED_SUMMARY = 200


def _tag(text: str, name: str) -> str:
    match = re.search(rf"<{name}>(.*?)</{name}>", text, re.S)
    return match.group(1).strip() if match else ""


def _unescape(text: str) -> str:
    r"""A body as a person would read it.

    The CLI writes these as XML, so ``>=`` arrives as ``&gt;=``; and a body
    that was itself JSON-escaped arrives as one line with a literal ``\n``
    in it. The second is only undone when the text has no real line breaks
    of its own, so a body that merely mentions ``\n`` keeps it.
    """
    text = html.unescape(text)
    if "\\n" in text and "\n" not in text.strip():
        text = text.replace("\\n", "\n").replace("\\t", "\t")
    return text


def injected_event(text: str) -> dict | None:
    """A CLI-injected user turn as a ``background`` event, or None.

    One classifier for every reader — the live stream (``chat_session.
    _normalise``), this module's replay, and a scrollback the panel saved
    before this existed — because a second copy of "which user turns are
    not the person" is the copy that lets one through. ``None`` means the
    text is not one of these and the caller decides what it is.
    """
    stripped = (text or "").lstrip()
    kind = next((k for tag, k in _INJECTED.items()
                 if stripped.startswith(tag)), None)
    if kind is None:
        return None
    if kind == "task":
        status = _unescape(_tag(stripped, "status"))
        summary = _unescape(_tag(stripped, "summary"))
        body = _tag(stripped, "result")
        if not body:
            # No result block: what follows the notification (the CLI
            # appends where the output can be read) is the body there is.
            body = stripped.split("</task-notification>", 1)[-1].strip()
        heading = summary or ("Background task " + (status or "finished"))
    else:
        status = ""
        body = _tag(stripped, "system-reminder") or stripped
        heading = "Note from Claude Code"
    heading = " ".join(heading.split())
    if len(heading) > MAX_INJECTED_SUMMARY:
        heading = heading[:MAX_INJECTED_SUMMARY - 1] + "…"
    return {"type": "background", "kind": kind, "status": status,
            "summary": heading, "text": _clip(_unescape(body))}


def injected_events(text: str) -> list[dict] | None:
    """What the chat shows for a CLI-injected turn: None if it is not one.

    A finished task is news in the conversation and becomes one collapsed
    row; a reminder is the CLI talking to the model, was never shown, and
    is still not. Either way it is never a bubble.
    """
    event = injected_event(text)
    if event is None:
        return None
    return [event] if event["kind"] == "task" else []


def _escape(path: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def project_dir(cwd: str) -> Path | None:
    """The directory Claude Code files this working directory's chats in.

    The name is derived, so it is checked rather than trusted: if it is not
    there, fall back to asking the transcripts themselves which directory
    they ran in. That costs one line read per project and only happens when
    the derived name is wrong.
    """
    root = Path(CONFIG_DIR) / "projects"
    guess = root / _escape(cwd)
    if guess.is_dir():
        return guess
    if not root.is_dir():
        return None
    try:
        candidates = sorted(root.iterdir(), key=lambda p: p.stat().st_mtime,
                            reverse=True)
    except OSError:
        return None
    for candidate in candidates:
        if not candidate.is_dir():
            continue
        for entry in _iter_sessions(candidate):
            first = _first_line(entry)
            if first and first.get("cwd") == cwd:
                return candidate
            break   # one session per project is enough to identify it
    return None


def _iter_sessions(directory: Path):
    """The transcripts in a directory, newest file first: regular files
    only, judged without following a link. The CLI runs as the claude user
    and owns this folder, and the panel reading it is root, so a
    `<id>.jsonl` that is a symlink is somebody pointing root at a file of
    root's (a link to a missing file also used to empty the whole list)."""
    found = []
    try:
        entries = list(directory.glob("*.jsonl"))
    except OSError:
        return []
    for path in entries:
        try:
            st = path.lstat()
        except OSError:
            continue
        if S_ISREG(st.st_mode):
            found.append((st.st_mtime, path))
    found.sort(key=lambda pair: pair[0], reverse=True)
    return [path for _, path in found]


def _first_line(path: Path) -> dict | None:
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.strip():
                    return json.loads(line)
    except (OSError, ValueError):
        return None
    return None


def _message_text(entry: dict) -> str:
    """The text of a user/assistant entry, or "" if it carries none."""
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "".join(
        block.get("text", "") for block in content
        if isinstance(block, dict) and block.get("type") == "text")


def _is_prompt(entry: dict) -> bool:
    if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isSidechain"):
        return False
    if entry.get("isCompactSummary"):
        # What Claude Code wrote when it summed the conversation up, filed
        # as the person's turn: pages of it, under their name.
        return False
    text = _message_text(entry).strip()
    if not text:
        return False
    return not text.startswith(_NOT_A_PROMPT)


def title_of(path: Path) -> str:
    """The conversation's first genuine user message, as a one-line title."""
    return _first_prompt(path)[:MAX_TITLE_CHARS]


# A machine run opens with the prompt brAIn built, not with anything a
# person typed, so its first message is the worst possible title: every
# card run reads "INSIGHT CATEGORY: …", every asked card "The user asked
# this question about their home — …", and the list of them is a column of
# identical openers cut off before the part that tells them apart. These
# pull out the part that does. Display only: `title_of` stays the literal
# opener.
_CARD_TITLE_RE = re.compile(r"^INSIGHT CATEGORY:\s*(.+?)(?:\s+ANALYSIS FOCUS:|$)")
_QUESTION_RE = re.compile(r"\bQUESTION:\s*(.+?)(?:\s+Choose the most fitting|$)")
_FIXED_TITLES = (
    ("Propose insight cards worth adding", "Ideas for new cards"),
)


# The openers brAIn itself writes when IT starts a conversation, matched
# exactly, each with the title a person reads for it (#882). Nothing here
# guesses from how a text reads: a first message that is none of these is
# the person's own words, and their words are their chat's title, folded
# to one line and clipped for length, nothing else (`clip_title`). An
# opener that knows its title at the moment it opens records it
# (`run_sources.record_title`: the panel's Ask, a discussion, Morph's Ask
# line and Tell), and that wins; these name the conversations that already
# existed, and the classic terminal's, whose session id is not known.
# The openers the PANEL writes under the person's own source ("you"): an
# ask-about, Personality's and Instructions' Ask, Talk it through. A person
# could start a message the same way, so each is matched WHOLE — its fixed
# head and its fixed closing words, the variable middle (what was pointed
# at, what is set) in between — never by a prefix; and since #882 each
# records its title as it opens, so these only name older ones.
_ASK_ABOUT_RE = re.compile(r"^I'm in the brAIn panel \([^)\n]*\) and pointed at this:\n")
_ASK_DEFAULT_WORDS = ("Talk with me about it: what it is, what it means for "
                      "the house, and what could be done.")
_ASK_TAIL = "If I ask you to do something with it, do it,"
_ASK_TAIL_WHOLE = (
    "If I ask you to do something with it, do it, whether or not the panel "
    "has a button for it. If brAIn cannot do it, say whether that is a gap "
    "in brAIn itself (and offer to file it with report_bug) or something "
    "outside what brAIn can reach.")
_ON_PAGE_RE = re.compile(r"^\(on the page: .*\)$")
_INSTRUCTION_RE = re.compile(
    r"^I want to talk about one of brAIn's instructions: \"(?P<name>[^\"\n]+)\"\.")
_INSTRUCTION_TAIL = "Read it, tell me what it makes brAIn do, and help me change it."
_TUNE_WHOLE = (
    "Lead this conversation: interview me about how you should be in this "
    "house. I will answer; you ask. How to run it: - Your first message is "
    "your opening question, with no preamble. - One question at a time, "
    "short. Ask about how you should BE (how long your messages are, your "
    "humour, how blunt, when to speak up, how to take a correction), never "
    "about a person, and never what the list below already answers. - Where "
    "you can, offer two contrasting ways you could say the same real thing "
    "and ask which is closer. Use something you actually said lately when "
    "you have it. - After five or six questions, or when I say enough, say "
    "back in a few lines what you will change. - Then record each thing you "
    "learned, one call each, in the shell: brain tune \"<what you asked>\" "
    "\"<what I answered, in my words>\". Do not edit any file for this and "
    "do not use note_personality_change.")
_PERSONALITY_HEAD = ("I want to talk with you about who you are in this "
                     "house: your personality.")
_PERSONALITY_TAIL = (
    "When we settle a change to how you speak or behave, record it with "
    "note_personality_change in one sentence, and if the persona itself "
    "should change, tell me what to put in \u2699 \u203a Personality.")
# The machine sources' openers: matched ONLY on a conversation the
# registry recorded as that source's, because a person can type anything.
_MORPH_LEARNING = "MORPH · learning pass."
# What `automation-listener.sh` puts in front of a task that asked for
# memory (`task_memory_block`): the opener follows it. Only on the
# listener's own runs: a person who types the same words typed them.
_MEMORY_LEAD = "Known about this home:\n"
_MEMORY_SOURCES = ("morph", "automation")
_MORPH_ASK = "Someone typed this into the Ask line of Morph,"
_MORPH_ASK_WORDS = "\nThey wrote:\n"
_MORPH_TELL = "MORPH · a change request for this house's dashboard"
_MORPH_TELL_ASKED_RE = re.compile(r"^Asked: \u201c(.*?)\u201d\nTarget: ", re.M | re.S)
# The voice faces: the person's words are the last line of the first
# message, after the local time and any context (`assist-worker-pool.py`).
_VOICE_OPENERS = ("(Local time: ", "Previous conversation:")
_VOICE_REFLECTION = "From this smart-home voice conversation, extract"


def clip_title(text: str) -> str:
    """A title as a person reads it: one line, at most `MAX_TITLE_CHARS`,
    cut on a word with "…". Nothing else is taken off — a person's ":)",
    "> why" and "- add milk" are what they typed."""
    return textclip.clip(" ".join(str(text or "").split()), MAX_TITLE_CHARS)


SHORT_TITLE_WORDS = 7

# How a request opens before it says what it is about: greetings and polite
# frames ("Can you tell me why ..."). Taken off the front, so the title is
# the subject and not the manners.
_LEAD_IN_RE = re.compile(
    r"^(?:(?:hey|hi|hello|ok|okay|so|and|please|brain|brAIn)[\s,:!.-]+"
    r"|(?:can|could|would|will)\s+you(?:\s+please)?\s+"
    r"|(?:i(?:'d| would)? (?:like|want|need)(?: you)? to|i'd like to know|i want to know)\s+"
    r"|(?:tell|show|help) me(?: (?:to|how|why|what|about))?\s+"
    r"|(?:let me know|do you know|i wonder|i was wondering)\s+(?:if |why |how |what )?)",
    re.I)


def short_title(text: str) -> str:
    """A short summary title for a chat's opener, built from the request
    itself (no model run): its first line and first sentence, the polite
    lead-in taken off, cut at the first clause when that still has a few
    words, at most `SHORT_TITLE_WORDS` words, "\u2026" where it was cut, the
    first letter capital. The whole message is one press away."""
    line = next((ln.strip() for ln in str(text or "").splitlines() if ln.strip()), "")
    line = re.split(r"(?<=[.?!])\s", line, maxsplit=1)[0]
    for _ in range(4):
        trimmed = _LEAD_IN_RE.sub("", line, count=1).lstrip()
        if trimmed == line or not trimmed:
            break
        line = trimmed
    clause = re.split(r"[,;:\u2014]\s", line, maxsplit=1)[0]
    if len(clause.split()) >= 3:
        line = clause
    words = line.split()
    cut = len(words) > SHORT_TITLE_WORDS
    head = " ".join(words[:SHORT_TITLE_WORDS]).rstrip(".,;:!?-\u2013\u2014 ")
    if not head:
        return clip_title(text)
    head = head[0].upper() + head[1:]
    return clip_title(head + ("\u2026" if cut else ""))


def _request_after_context(raw: str) -> str:
    """What the person asked when brAIn put a context block in front of it:
    the last paragraph, since the block is a run of lines and the request
    follows it after a blank line."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", str(raw or "")) if p.strip()]
    return paras[-1] if len(paras) > 1 else ""


def _ask_about_title(raw: str) -> str:
    """The person's own words typed after the quote, else "About <the
    first quoted line>". The quote is the lines that start with "> "."""
    words, quote = [], []
    for line in raw.splitlines()[1:]:
        if line.startswith("> ") or line == ">":
            quote.append(line[2:].strip())
            continue
        line = line.strip()
        if line.startswith(_ASK_TAIL):
            break
        if not line or _ON_PAGE_RE.match(line) or line == _ASK_DEFAULT_WORDS:
            continue
        words.append(line)
    if words:
        return clip_title(" ".join(words))
    first = next((q for q in quote if q), "")
    return clip_title(f"About {first}") if first else "Something on the page"


def known_title(raw: str, source: str = "you") -> str | None:
    """The title for a first message that is one of brAIn's own openers,
    or None for anything else. ``raw`` keeps its lines; ``source`` is what
    the registry recorded for the conversation, and each machine's opener
    is recognised only under that machine's source: a conversation that is
    the person's own ("you") is never retitled by how it starts, except by
    the panel's own openers matched whole."""
    raw = str(raw or "").strip()
    if not raw:
        return None
    folded = " ".join(raw.split())
    if source in ("you", ""):
        if _ASK_ABOUT_RE.match(raw) and folded.endswith(_ASK_TAIL_WHOLE):
            return _ask_about_title(raw)
        if folded.startswith(_TUNE_WHOLE):
            return "How brAIn should be in this house"
        if folded.startswith(_PERSONALITY_HEAD) and folded.endswith(_PERSONALITY_TAIL):
            return "brAIn's personality"
        m = _INSTRUCTION_RE.match(folded)
        if m and folded.endswith(_INSTRUCTION_TAIL):
            return clip_title(f"brAIn's instruction \u201c{m.group('name')}\u201d")
        return None
    if source in _MEMORY_SOURCES and raw.startswith(_MEMORY_LEAD):
        at = [raw.find(o) for o in (_MORPH_ASK, _MORPH_TELL, *MORPH_OPENERS)]
        at = [i for i in at if i > 0]
        if not at:
            return None
        raw = raw[min(at):]
        folded = " ".join(raw.split())
    if source == "voice" and raw.startswith(_VOICE_OPENERS):
        last = raw.splitlines()[-1].strip()
        if last.startswith("USER: "):
            last = last[len("USER: "):]
        return clip_title(last) or None
    if source == "memory" and raw.startswith(_VOICE_REFLECTION):
        return "Remembering what was said to Assist"
    if source == "morph":
        if raw.startswith(_MORPH_ASK) or (
                folded.startswith(MORPH_OPENERS[3]) and _MORPH_ASK in raw):
            # The card's context comes first and the person's words last,
            # after Morph's own frame (`converse.prompt_for`).
            words = raw[raw.find(_MORPH_ASK):].split(_MORPH_ASK_WORDS, 1)
            return clip_title(words[1]) if len(words) == 2 and words[1].strip() \
                else "A question from the dashboard"
        if raw.startswith(_MORPH_TELL):
            m = _MORPH_TELL_ASKED_RE.search(raw)
            return clip_title(m.group(1)) if m and m.group(1).strip() \
                else "A change to the dashboard"
        if folded.startswith(_MORPH_LEARNING):
            return "The dashboard learning from how it is used"
    if source == "card":
        m = _CARD_TITLE_RE.match(folded)
        if m:
            return clip_title(m.group(1))
        if folded.startswith("The user asked this question"):
            m = _QUESTION_RE.search(folded)
            if m:
                return clip_title(m.group(1))
        for prefix, title in _FIXED_TITLES:
            if folded.startswith(prefix):
                return title
    return None


def title_for(raw: str, source: str = "you", recorded: str = "",
              generated: str = "") -> str:
    """The title a person reads for a conversation: the one its opener
    recorded, else the title of an opener brAIn wrote, else the short title
    Claude Code itself wrote for the session (`generated`, read off the
    transcript: no run is made for it), else — for a run a machine claimed
    whose opener is none of those — what that machine is, else the person's
    own words, clipped."""
    if recorded:
        return clip_title(recorded)
    known = known_title(raw, source)
    if known is not None:
        return known
    if generated and source in ("you", "", "morph", "voice", "automation"):
        return clip_title(generated)
    if source in _MEMORY_SOURCES and str(raw or "").lstrip().startswith(_MEMORY_LEAD):
        # A task an automation sent with memory in front: what follows the
        # block is the automation's prompt, and where the block ends is not
        # marked, so the title is what it is rather than a guess at it.
        asked = _request_after_context(raw)
        if asked:
            return short_title(asked)
        return ("An automation ran a task" if source == "automation"
                else "A conversation an automation started")
    if source not in ("you", "", "morph", "voice", "automation"):
        meta = run_sources.SOURCES.get(source) or {}
        blurb = str(meta.get("blurb") or "")
        if blurb:
            return blurb[0].upper() + blurb[1:]
    if str(raw or "").lstrip().startswith((_MEMORY_LEAD, categories.MEMORY_HEAD)):
        # brAIn's own context block, put in front of a prompt by the code
        # that sent it: never a person's words, whoever the registry says
        # started the conversation. It is named by what follows the block.
        asked = _request_after_context(raw)
        return short_title(asked) if asked else "A conversation brAIn started"
    return short_title(raw)


def display_title(path: Path, source: str = "you", recorded: str = "") -> str:
    """The title a person should read for a conversation in the list."""
    return title_for(_first_prompt(path, fold=False), source, recorded,
                     _generated_title(path))


def _generated_title(path: Path) -> str:
    """The short title Claude Code wrote for a session, if it wrote one: an
    `ai-title` entry, or a `custom-title` entry where the session was
    renamed (the rename wins). It is the model's own summary of the chat,
    already in the file, so a list row costs a read and not a run. Looked
    for in the tail first, where the CLI keeps the latest, then in the lines
    the opener is read from. Empty when there is none."""
    def pick(lines):
        found = {}
        for line in lines:
            if '-title"' not in line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            kind = entry.get("type") if isinstance(entry, dict) else None
            key = {"ai-title": "aiTitle", "custom-title": "customTitle"}.get(kind)
            text = entry.get(key) if key else None
            if isinstance(text, str) and text.strip():
                found[kind] = text
        return found.get("custom-title") or found.get("ai-title") or ""
    try:
        with path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - TAIL_BYTES))
            tail = fh.read().decode("utf-8", errors="replace").splitlines()
        if size > TAIL_BYTES and tail:
            tail = tail[1:]          # the first line of a mid-file seek is torn
        got = pick(tail)
        if got:
            return got
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            head = [ln for _, ln in zip(range(TITLE_SCAN_LINES), fh)]
        return pick(head)
    except OSError:
        return ""


def _first_prompt(path: Path, fold: bool = True) -> str:
    """The first genuine user message, uncut: whitespace folded, or with its
    lines kept when ``fold`` is False (`known_title` reads lines)."""
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for count, line in enumerate(fh):
                if count > TITLE_SCAN_LINES:
                    break
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if _is_prompt(entry):
                    text = _message_text(entry)
                    return " ".join(text.split()) if fold else text.strip()
    except OSError:
        # A transcript that cannot be read has no title to offer.
        pass
    return ""


# A person's conversations kept past Claude Code's own clean-up. The CLI
# deletes every transcript older than its `cleanupPeriodDays` (30) when it
# starts, and in /config's folder that is everyone's: background runs file
# about fifty a day there beside a person's few. So each conversation of a
# person's (an unclaimed id, `run_sources`) is hard-linked here as a listing
# meets it: the same file, so nothing is copied and every later turn is in
# both, and it outlives the CLI's delete. Read back by `listing`, `locate`
# and `restore_archived` (a resume puts it back where the CLI looks). An id
# claimed after it was kept (the automation listener claims after its run)
# is dropped when next met, and a run nobody claimed is known by brAIn's own
# opener (`machine_openers`). A link needs one filesystem; on another,
# nothing is kept and the CLI's own copy is all there is.
ARCHIVE_DIR = os.environ.get("BRAIN_CHAT_ARCHIVE", "/data/chat-archive")
# The newest this many of the ones the CLI has deleted. One it still holds
# is a link that costs nothing and never counts, or a busy month in its
# folder pushed out a person's older conversations.
ARCHIVE_MAX = int(os.environ.get("BRAIN_CHAT_ARCHIVE_MAX", "600"))
# What `take_out_machines` took out of the archive waits here, a folder a
# day, inside the archive's own folder and so out of backups with it.
ASIDE_NAME = "aside"
ASIDE_DAYS = 30


def _archive_for(cwd: str) -> Path:
    return Path(ARCHIVE_DIR) / _escape(cwd)


def _regular(path: Path) -> os.stat_result | None:
    """The file's own status when it is a regular file, never a link's
    target; None otherwise."""
    try:
        st = path.lstat()
    except OSError:
        return None
    return st if S_ISREG(st.st_mode) else None


def _keep(path: Path, owner: int, archive: Path) -> None:
    """Hard-link one person transcript into the archive.

    The panel is root and the folder is the claude user's, so what is linked
    is checked first: a regular file (a symlink is never followed, by the
    look or by the link) owned by ``owner``, the user the folder belongs
    to, as every transcript the CLI writes is. A `<id>.jsonl` planted to
    point at a root-only file is skipped, and a file swapped in between the
    look and the link is found by its inode afterwards and unlinked."""
    st = _regular(path)
    if st is None or st.st_uid != owner:
        return
    target = archive / path.name
    try:
        have = _regular(target)
        if have is not None:
            if (have.st_dev, have.st_ino) == (st.st_dev, st.st_ino):
                return
            if have.st_size >= st.st_size:
                return
        if os.path.lexists(target):
            target.unlink()
        Path(ARCHIVE_DIR).mkdir(mode=0o700, exist_ok=True)
        archive.mkdir(mode=0o700, exist_ok=True)
        os.link(path, target, follow_symlinks=False)
        made = target.lstat()
        if (made.st_dev, made.st_ino) != (st.st_dev, st.st_ino):
            target.unlink()
    except OSError:
        # Keeping is a nicety: the CLI still holds the conversation today.
        pass


def _prune_archive(archive: Path, claimed: dict, present: set) -> None:
    """Claimed ids out, and the oldest past the cap of those the CLI no
    longer holds (`present` is the ones it does)."""
    gone = 0
    for path in _iter_sessions(archive):
        if path.stem not in claimed:
            gone += path.stem not in present
            if path.stem in present or gone <= ARCHIVE_MAX:
                continue
        try:
            path.unlink()
        except OSError:
            pass


# The files whose first message was read and is a person's, by inode: read
# once, not on every listing.
_A_PERSONS: set[tuple] = set()


def _unclaimed_source(path: Path) -> str:
    """The face an unclaimed transcript's opener names, "" for a person's."""
    st = _regular(path)
    if st is None or (st.st_dev, st.st_ino) in _A_PERSONS:
        return ""
    first = _first_prompt(path, fold=False)
    source = machine_openers.source_of(first)
    if first and not source:
        _A_PERSONS.add((st.st_dev, st.st_ino))
    return source


def _sessions_with_archive(cwd: str, directory: Path,
                           default_source: str) -> tuple[list[Path], dict]:
    """Every transcript to consider, newest file first, and the claims.

    In a folder where an unclaimed id is a person's ("you"), the person's
    transcripts are kept in the archive as they are met, and those the CLI
    has since deleted are listed from there. One met for the first time that
    opens as a background run does is claimed as that run's instead."""
    paths = _iter_sessions(directory)
    claimed = run_sources.lookup(p.stem for p in paths)
    if default_source != "you":
        return paths, claimed
    archive = _archive_for(cwd)
    try:
        owner = directory.lstat().st_uid
    except OSError:
        return paths, claimed
    for path in paths:
        if path.stem in claimed:
            continue
        source = _unclaimed_source(path)
        if source:
            run_sources.record(path.stem, source)
            claimed[path.stem] = source
        else:
            _keep(path, owner, archive)
    if archive.is_dir():
        present = {p.stem for p in paths}
        gone = [p for p in _iter_sessions(archive) if p.stem not in present]
        if gone:
            claimed.update(run_sources.lookup(p.stem for p in gone))
            paths = sorted(paths + gone, key=_mtime, reverse=True)
        _prune_archive(archive, claimed, present)
    return paths, claimed


TAKEN_OUT_MARKER = os.environ.get("BRAIN_CHAT_MACHINES_MARKER",
                                  "/data/.chat-archive-machines-out")


def take_out_machines(cwd: str) -> int:
    """Once: every background run filed as a person's, in the CLI's folder
    and in the archive, claimed as what it is. Returns how many.

    Claims were once lost while the transcripts were still there, so the
    archive holds runs nobody claimed. Its copies go to `ASIDE_NAME` for
    `ASIDE_DAYS` rather than away. Marker-guarded: from here on a run is told
    apart as it is first met (`_sessions_with_archive`)."""
    marker = Path(TAKEN_OUT_MARKER)
    if marker.exists():
        return 0
    archive = _archive_for(cwd)
    directory = project_dir(cwd)
    held = _iter_sessions(archive) if archive.is_dir() else []
    paths = held + (_iter_sessions(directory) if directory is not None else [])
    claimed = run_sources.lookup(p.stem for p in paths)
    found: dict[str, str] = {}
    for path in paths:
        if path.stem in claimed:
            continue
        source = found.get(path.stem) or _unclaimed_source(path)
        if not source:
            continue
        if path.parent == archive and not _set_aside(path):
            continue
        found[path.stem] = source
    for session_id, source in found.items():
        run_sources.record(session_id, source)
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(f"{int(time.time())}\n", encoding="utf-8")
    except OSError:
        # It runs again next start: a run already claimed is skipped.
        pass
    return len(found)


def _set_aside(path: Path) -> bool:
    """Move one archived transcript into today's folder of the ones taken
    out. By rename, so nothing is read, copied or followed."""
    folder = Path(ARCHIVE_DIR) / ASIDE_NAME / f"{dt.date.today():%Y-%m-%d}"
    try:
        for made in (folder.parent, folder):
            made.mkdir(mode=0o700, exist_ok=True)
            if not S_ISDIR(made.lstat().st_mode):
                return False
        os.replace(path, folder / path.name)
    except OSError:
        return False
    return True


def _prune_aside() -> None:
    """The days that have been set aside for `ASIDE_DAYS`, gone."""
    last = f"{dt.date.today() - dt.timedelta(days=ASIDE_DAYS):%Y-%m-%d}"
    try:
        days = [d for d in (Path(ARCHIVE_DIR) / ASIDE_NAME).iterdir()
                if S_ISDIR(d.lstat().st_mode) and d.name < last]
    except OSError:
        return
    for day in days:
        shutil.rmtree(day, ignore_errors=True)


def _mtime(path: Path) -> float:
    st = _regular(path)
    return st.st_mtime if st is not None else 0.0


def locate(cwd: str, session_id: str) -> Path | None:
    """One conversation's transcript: the CLI's, else the archive's. Only a
    regular file, never through a link."""
    if not _SESSION_ID_RE.fullmatch(session_id or ""):
        return None
    directory = project_dir(cwd)
    if directory is not None:
        path = directory / f"{session_id}.jsonl"
        if _regular(path) is not None:
            return path
    kept = _archive_for(cwd) / f"{session_id}.jsonl"
    return kept if _regular(kept) is not None else None


def restore_archived(cwd: str, session_id: str) -> bool:
    """Put a conversation the CLI deleted back where `--resume` looks.

    Linked back and stamped now first (one inode, so both names carry the
    stamp), so the CLI's clean-up does not take it again on the start that
    resumes it. True when it is there to resume."""
    if not _SESSION_ID_RE.fullmatch(session_id or ""):
        return False
    directory = project_dir(cwd)
    if directory is None:
        return False
    path = directory / f"{session_id}.jsonl"
    if _regular(path) is not None:
        return True
    kept = _archive_for(cwd) / f"{session_id}.jsonl"
    if _regular(kept) is None:
        return False
    try:
        os.utime(kept)
        os.link(kept, path, follow_symlinks=False)
    except OSError:
        return False
    return True


# Background runs filed under a person's conversations in the terminal's
# own `/resume`. That picker is Claude Code's: it lists every transcript in
# /config's folder by file mtime, and background runs (voice, Morph, the
# listeners, study, memory) write about fifty a day there, so a person's
# conversation from yesterday sat under a page of them. Nothing in a
# transcript is written; each CLAIMED transcript's mtime is moved back by
# this much once, after it was last written (`age_background`, the panel's
# transcripts loop). A shift, not a floor, so the runs keep their order
# among themselves (the panel's own filtered scans go by mtime too).
#   - A person's conversations (unclaimed ids) never age, nor the engine's
#     folder, nor the archive.
#   - What ages loses this much of the CLI's 30-day clean-up (which judges
#     by mtime): a background transcript is deleted 23 days after its last
#     write instead of 30. A voice follow-up resumes
#     within minutes; a Morph conversation a person carries on in the chat
#     is the one that can feel it, and each turn there writes the file,
#     which resets the mtime and starts its 23 days again.
#   - A later append by the CLI sets the mtime to now; the next pass moves
#     it back again from there. A file is a candidate only while its mtime
#     is within the shift of now, so a moved one is never moved twice.
# What it buys: every conversation of a person's touched in the last week
# lists above every background run that has been through a pass.
BACKGROUND_SHIFT_S = 7 * 86400


def age_background(cwd: str) -> int:
    """Move claimed transcripts' mtime back by BACKGROUND_SHIFT_S, once
    per write. Returns how many moved; never raises."""
    directory = project_dir(cwd)
    if directory is None:
        return 0
    since = time.time() - BACKGROUND_SHIFT_S
    recent = []
    for path in _iter_sessions(directory):      # newest first
        st = _regular(path)
        if st is None:
            continue
        if st.st_mtime <= since:
            break
        recent.append((path, st))
    if not recent:
        return 0
    claimed = run_sources.lookup(path.stem for path, _ in recent)
    moved = 0
    shift_ns = BACKGROUND_SHIFT_S * 1_000_000_000
    for path, st in recent:
        if path.stem not in claimed:
            continue
        try:
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns - shift_ns),
                     follow_symlinks=False)
        except (OSError, NotImplementedError):
            continue
        moved += 1
    return moved


def listing(cwd: str, limit: int = 30,
            sources: tuple[str, ...] | None = None,
            default_source: str = "you") -> list[dict]:
    """Recent conversations for this working directory, newest first.

    "Newest" means the newest thing anyone SAID, not the file's mtime: the
    CLI touches a session file the moment it is resumed, before a word is
    exchanged (see ``_last_activity``), so ordering by mtime made merely
    browsing old conversations shuffle them all to the top stamped "just
    now". The scan is still mtime-ordered — a touch only ever moves a file
    *up*, so the newest activity is always inside the top of an mtime scan
    — but what a row reports, and where it sorts, is its last entry's own
    timestamp.

    Each row carries the face that started it (``source``). Everything the
    add-on runs by itself claims its session id up front (run_sources), so
    an unclaimed id means a person typed it — which is why ``"you"`` is the
    default rather than something guessed from the opening message.

    ``sources`` keeps only those faces. Filtering here rather than in the
    panel is what makes ``limit`` mean "this many rows you asked for": a
    house whose voice assistant makes a session per command would otherwise
    spend a whole page of 30 on machine chats and hand back four of yours.

    ``default_source`` is what an unclaimed id means, and it depends on the
    directory: in /config it means a person typed it ("you"), while in the
    engine's directory nothing is anyone's typing — the caller passes ""
    there, and an unclaimed row (the auth self-check, mostly) is dropped
    rather than mislabelled.
    """
    directory = project_dir(cwd)
    if directory is None:
        return []
    wanted = set(sources) if sources else None
    rows = []
    # Bounded even when the filter matches nothing: a directory of ten
    # thousand voice sessions must not turn one listing into ten thousand
    # title reads. Unfiltered still over-scans (LIST_SCAN, not limit) so
    # the activity sort below has room to demote touched-but-idle files.
    #
    # **The cap counts rows the filter keeps, not files.** It counted every
    # file, and background runs write about fifty a day into /config's
    # folder, so the newest 400 files were about a week: a person's
    # conversation from ten days ago was never read, and dropped off the
    # Chats list. Whose a file is costs one ledger read for the whole
    # folder (the claims, by id), so files the filter drops are skipped
    # before any of them is opened.
    scan_cap = MAX_FILTER_SCAN if wanted is not None else LIST_SCAN
    paths, claimed = _sessions_with_archive(cwd, directory, default_source)
    for path in paths:
        if wanted is not None \
                and claimed.get(path.stem, default_source) not in wanted:
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        # A file with nothing in it is a session that was opened and never
        # used; offering it as something to resume is a dead end.
        if stat.st_size < 200:
            continue
        rows.append({"id": path.stem, "path": path,
                     "modified": _last_activity(path, stat.st_mtime)})
        if len(rows) >= scan_cap:
            break
    rows.sort(key=lambda r: r["modified"], reverse=True)
    named = run_sources.titles(row["id"] for row in rows)
    out = []
    for row in rows:
        source = claimed.get(row["id"], default_source)
        if not source or (wanted is not None and source not in wanted):
            continue
        out.append({
            "id": row["id"],
            "title": display_title(row["path"], source,
                                   named.get(row["id"], "")) or "(no opening message)",
            "modified": row["modified"],
            "age": _age(row["modified"]),
            "source": source,
        })
        if len(out) >= limit:
            break
    return out


def _last_activity(path: Path, mtime: float) -> float:
    """When something last happened IN a conversation, not to its file.

    Claude Code bumps a session file's mtime the moment it is resumed —
    before any message is exchanged (verified against CLI 2.1.234: spawning
    ``--resume`` and killing it without a turn leaves the size unchanged
    and the mtime fresh). The panel resumes a conversation just to LOOK at
    it, so mtime made the act of browsing rewrite the rail's own ordering.
    The entries themselves are stamped as they are written; the newest
    stamped one is the honest "last activity". The untimestamped lines at
    the tail (``last-prompt``, ``mode``) are housekeeping, skipped.

    Falls back to the mtime when no stamped entry is in the tail window —
    an mtime that may be a touch is still better than no answer at all.
    """
    try:
        with path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - TAIL_BYTES))
            tail = fh.read().decode("utf-8", errors="replace")
    except OSError:
        return mtime
    lines = tail.splitlines()
    if size > TAIL_BYTES and lines:
        lines = lines[1:]           # the first line of a mid-file seek is torn
    for line in reversed(lines):
        line = line.strip()
        if not line:
            continue
        try:
            at = _stamp(json.loads(line))
        except (ValueError, AttributeError):
            continue
        if at is not None:
            return at
    return mtime


def _stamp(entry: dict) -> float | None:
    """When the CLI wrote an entry; None for one it did not stamp."""
    stamp = entry.get("timestamp")
    if not isinstance(stamp, str):
        return None
    try:
        return dt.datetime.fromisoformat(
            stamp.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def source_counts(cwd: str, limit: int = 200,
                  default_source: str = "you") -> dict[str, int]:
    """How many recent conversations belong to each face.

    Deliberately not ``listing()``: a count needs the id and nothing else,
    and listing reads up to 400 lines of every transcript to find its
    title. Paying for two hundred title scans to draw a number on a chip
    is how a filter row becomes the most expensive thing on the tab.

    Same ``default_source`` contract as ``listing``: "" means an unclaimed
    id counts toward nobody.
    """
    directory = project_dir(cwd)
    if directory is None:
        return {}
    ids = []
    for path in _iter_sessions(directory):
        try:
            if path.stat().st_size < 200:
                continue
        except OSError:
            continue
        ids.append(path.stem)
        if len(ids) >= limit:
            break
    claimed = run_sources.lookup(ids)
    counts: dict[str, int] = {}
    for session_id in ids:
        key = claimed.get(session_id, default_source)
        if key:
            counts[key] = counts.get(key, 0) + 1
    return counts


# What Morph sends brAIn opens with Morph's own fixed words (read off
# `brain/morph/service/tell.py`, `learning.py` and `converse.py`, whitespace
# folded the way `_first_prompt` folds it): a change request, the learning
# pass, and a conversation from its Ask line — the last either bare or led
# by a card's context. Morph's tasks now say who sent them
# (`"source": "morph"`, claimed by the automation listener); these label
# the ones already on disk, which were filed as Automation or as nobody's.
MORPH_OPENERS = (
    "MORPH · a change request for this house's dashboard",
    "MORPH · learning pass.",
    "Someone typed this into the Ask line of Morph,",
    "The card they were using sent this with their words. It is context for "
    + "the question, not what they said:",
)
# Relabelled from these only: an unclaimed row ("") and one the listener
# claimed as Automation before it knew Morph's tasks from anybody else's.
MORPH_RELABEL_FROM = ("", "automation")
MORPH_RELABEL_MARKER = os.environ.get("BRAIN_MORPH_RELABEL_MARKER",
                                      "/data/.run-sources-morph-relabelled")


def relabel_morph(cwd: str, limit: int = MAX_FILTER_SCAN) -> int:
    """Label the Morph transcripts already on disk as Morph's, once.

    Marker-guarded: once they are labelled, a scan of every conversation at
    every start finds nothing. Returns how many were labelled."""
    marker = Path(os.environ.get("BRAIN_MORPH_RELABEL_MARKER", MORPH_RELABEL_MARKER))
    if marker.exists():
        return 0
    count = 0
    directory = project_dir(cwd)
    if directory is not None:
        paths = []
        for path in _iter_sessions(directory):
            try:
                if path.stat().st_size < 200:
                    continue
            except OSError:
                continue
            paths.append(path)
            if len(paths) >= limit:
                break
        claimed = run_sources.lookup(p.stem for p in paths)
        for path in paths:
            if claimed.get(path.stem, "") not in MORPH_RELABEL_FROM:
                continue
            if title_of(path).startswith(MORPH_OPENERS) or \
                    _first_prompt(path).startswith(MORPH_OPENERS):
                if run_sources.record(path.stem, "morph"):
                    count += 1
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(f"{int(time.time())}\n", encoding="utf-8")
    except OSError:
        # It runs again next boot: a row already labelled Morph is skipped.
        pass
    return count


# Where a deleted conversation waits out the toast. On /data with the rest
# of our state, so the move stays on one filesystem in the shipped layout —
# and shutil.move copes if a custom CLAUDE_CONFIG_DIR puts it on another.
TRASH_DIR = os.environ.get("BRAIN_CHAT_TRASH", "/data/chat-trash")
# Comfortably past the undo token's TTL, and a cap besides: the trash is a
# grace period, not an archive, and an archive is exactly what the delete
# button promises not to quietly keep.
TRASH_TTL_S = 30 * 60
TRASH_MAX = 40
# Called with the id of a conversation that has left the trash for good, so
# the chat's own scrollback of it goes too (`chat_session` sets it).
on_gone = None

_SESSION_ID_RE = re.compile(r"[A-Za-z0-9._-]{1,120}")


def delete(cwd: str, session_id: str) -> dict | None:
    """Move one conversation out of Claude Code's store.

    Returns {"id", "path", "trash"} — enough for ``restore_deleted`` to put
    it back — or None when there is nothing under that id. The id is
    validated the same way ``transcript`` validates it, because it becomes
    a path either way.
    """
    path = locate(cwd, session_id)
    if path is None:
        return None
    # The archive's link goes too, or a deleted conversation comes back
    # from there on the next listing. Undo puts the file back where it was
    # and the next listing links it again.
    kept = _archive_for(cwd) / f"{session_id}.jsonl"
    if kept != path and _regular(kept) is not None:
        try:
            kept.unlink()
        except OSError:
            pass
    trash = Path(TRASH_DIR)
    try:
        trash.mkdir(parents=True, exist_ok=True)
        _prune_trash(trash, TRASH_MAX - 1)     # room for this one
        target = trash / f"{session_id}.jsonl"
        mtime = path.stat().st_mtime
        shutil.move(str(path), str(target))
        # The TTL is judged by mtime, and shutil.move preserves the
        # *conversation's* mtime — its last-activity time, routinely older
        # than the TTL, which made a just-deleted conversation "expired"
        # on arrival: the very next prune (the second id of one batch
        # delete, even) unlinked it while the toast still offered Undo.
        # The trash file's mtime is its time of *deletion*; the original
        # rides along for restore_deleted to put back.
        os.utime(target)
    except OSError:
        return None
    chat_pictures.forget(target)
    return {"id": session_id, "path": str(path), "trash": str(target),
            "mtime": mtime}


def restore_deleted(entry: dict) -> bool:
    """Put a deleted conversation back where it came from.

    Refuses over an occupied path rather than overwriting: session ids are
    UUIDs, so a file already there means something else went badly wrong,
    and losing it to an Undo would compound the mistake.
    """
    src = Path(str(entry.get("trash") or ""))
    dst = Path(str(entry.get("path") or ""))
    if not src.is_file() or not dst.name or dst.exists():
        return False
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        # Deletion stamped the trash copy's mtime; hand back the original
        # so the restored row keeps its place in the rail's ordering.
        mtime = entry.get("mtime")
        if isinstance(mtime, (int, float)) and mtime > 0:
            os.utime(dst, (mtime, mtime))
    except OSError:
        return False
    return True


def prune_trash() -> None:
    """The panel's loop's pass, so what was deleted is gone soon after its
    Undo is, and not when the next conversation is deleted. And the background
    runs set aside, once their days are up."""
    _prune_trash(Path(TRASH_DIR), TRASH_MAX)
    _prune_aside()


def _prune_trash(trash: Path, keep: int) -> None:
    """Expired entries out, and the oldest beyond ``keep`` with them."""
    try:
        entries = sorted(trash.glob("*.jsonl"),
                         key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return
    now = time.time()
    for i, path in enumerate(entries):
        try:
            if i >= keep or path.stat().st_mtime + TRASH_TTL_S < now:
                path.unlink()
                if on_gone is not None:
                    on_gone(path.stem)
        except OSError:
            # A file another prune got to first needs nothing more done.
            pass


def _age(when: float) -> str:
    secs = max(0.0, time.time() - when)
    if secs < 90:
        return "just now"
    if secs < 3600:
        return f"{round(secs / 60)} min ago"
    if secs < 86400:
        return f"{round(secs / 3600)} h ago"
    return f"{round(secs / 86400)} d ago"


def transcript(cwd: str, session_id: str, limit: int = REPLAY_EVENTS,
               pictures: bool = True, stamps: bool = False) -> list[dict]:
    """One conversation, in the chat pane's own event shapes.

    This is what turns "switch to chat" from a promise into the
    conversation: the CLI's stored messages are the same shapes it streams,
    so they render through exactly the same code path as a live turn.

    ``pictures`` False is for a reader of the words alone, which would
    otherwise unpack every attached picture to look at none of them.
    ``stamps`` True puts when the CLI wrote each one on it, as ``at``.
    """
    # Session ids are UUIDs and this becomes a path — refuse anything that
    # could climb out of the directory rather than sanitising it (`locate`,
    # which also reads a conversation the CLI deleted from the archive).
    path = locate(cwd, session_id)
    if path is None:
        return []
    events: list[dict] = []
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                shown = _replay(entry, pictures)
                if stamps:
                    at = _stamp(entry)
                    for event in shown:
                        event["at"] = at
                events.extend(shown)
                if len(events) > MAX_SCAN_EVENTS * 2:
                    del events[:len(events) - MAX_SCAN_EVENTS]
    except OSError:
        return []
    return _budget(events, limit)


# What a run's tool traffic may cost to read. Generous — an investigation
# reads histories — and bounded, because this is read once per case on
# the loop's thread pool and a pathological transcript must not stall it.
MAX_TOOL_TRAFFIC_CHARS = 2_000_000


def _tool_blocks(cwd: str, session_id: str):
    """`[(kind, name, text)]` for every tool call and result in one run's
    transcript, in order — `kind` is "use" or "result", `name` the tool a
    use called. None for a transcript that cannot be found or read."""
    path = locate(cwd, session_id)
    if path is None:
        return None
    blocks: list[tuple[str, str, str]] = []
    size = 0
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                message = entry.get("message") if isinstance(entry, dict) else None
                content = message.get("content") if isinstance(message, dict) else None
                if not isinstance(content, list):
                    continue
                for block in content:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "tool_use":
                        item = ("use", str(block.get("name") or ""),
                                json.dumps(block.get("input") or {}))
                    elif block.get("type") == "tool_result":
                        item = ("result", "", _result_text(block.get("content")))
                    else:
                        continue
                    blocks.append(item)
                    size += len(item[2])
                    if size > MAX_TOOL_TRAFFIC_CHARS:
                        return blocks
    except OSError:
        return None
    return blocks


def tool_traffic(cwd: str, session_id: str) -> str | None:
    """Everything a run SENT to its tools and got back, as one string.

    What `parse_case`'s invented-evidence guard has to read. It used to
    read the CLI's final reply instead, which is the one place the answer
    under test is written — so on a CLI that echoes its JSON every cited
    id was "read" and the guard was vacuous, and on one that answers with
    validated `structured_output` and a line of prose no neighbour was
    ever "read" and a real case was thrown away. Tool inputs and tool
    results are what the run actually touched; the assistant's own text
    is deliberately left out, final answer included.

    None — never "" — for a transcript that cannot be found or read,
    because "I could not look" and "it looked at nothing" are different
    claims, and only the second may refuse a case.
    """
    blocks = _tool_blocks(cwd, session_id)
    if blocks is None:
        return None
    return "\n".join(text for _kind, _name, text in blocks)


def tool_reads(cwd: str, session_id: str) -> dict | None:
    """What a run's tools RETURNED, what it asked them, and the names of
    the tools it called: `{"results": str, "asked": str, "tools": [name,
    …]}`, or None for a transcript that cannot be found or read.

    The upgrade advisor checks a quote against this (`upgrades.judge`),
    and that is why the inputs are left out where `tool_traffic` keeps
    them: an input is the run's own words, so a quote of the question it
    asked a tool would otherwise pass as something it read. `asked` is
    handed over beside them so a result that ECHOES its input (a search
    naming its query) can be told apart from one that read something.
    """
    blocks = _tool_blocks(cwd, session_id)
    if blocks is None:
        return None
    return {"results": "\n".join(text for kind, _n, text in blocks
                                 if kind == "result"),
            "asked": "\n".join(text for kind, _n, text in blocks
                               if kind == "use"),
            "tools": [name for kind, name, _t in blocks if kind == "use"]}


def _result_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(c.get("text") or "") for c in content
                         if isinstance(c, dict))
    return ""


def _budget(events: list[dict], limit: int = REPLAY_EVENTS) -> list[dict]:
    """The newest ``limit`` events, spent on the conversation first.

    A flat "newest N" looks obviously right and is badly wrong on a real
    session. Measured against an actual transcript: 1844 events, of which
    1701 were tool calls and their results — 92%. The 400-event window
    carried **3 of the 17 things the person had said**, and 24 of 126
    replies. Switching faces showed you the last few minutes of tool chatter
    and almost none of the conversation, which reads exactly like "it didn't
    all come over", because it hadn't.

    So speech is kept first — it is the conversation, and it is small — and
    whatever budget is left buys the most recent tool calls.
    """
    if len(events) <= limit:
        return events
    speech = [i for i, e in enumerate(events) if e["type"] in SPEECH]
    keep = set(speech[-limit:])
    room = limit - len(keep)
    if room > 0:
        rest = [i for i in range(len(events)) if i not in keep]
        keep.update(rest[-room:])
    return _pair_up([e for i, e in enumerate(events) if i in keep])


def _pair_up(events: list[dict]) -> list[dict]:
    """A tool call and its result, or neither.

    Trimming by count cuts wherever the budget runs out, which lands between
    a call and its result often enough to matter. Half a pair is not a
    smaller version of the whole: a call with no result renders as a spinner
    that never stops, and a result with no call renders as nothing at all
    while still costing a slot.
    """
    done = {e.get("id") for e in events if e["type"] == "tool_result"}
    called = {e.get("id") for e in events if e["type"] == "tool"}
    return [e for e in events
            if not (e["type"] == "tool" and e.get("id") not in done)
            and not (e["type"] == "tool_result" and e.get("id") not in called)]


def _replay(entry: dict, pictures: bool = True) -> list[dict]:
    """One stored entry → zero or more chat events.

    Deliberately close to ``chat_session._normalise`` but not shared with
    it: that one reads a live stream, where a ``user`` event is always a
    tool result coming back. Here a ``user`` entry is usually a person
    talking, and telling the two apart is the whole job.
    """
    if entry.get("isSidechain") or entry.get("isMeta"):
        return []
    etype = entry.get("type")

    if etype == "user" and entry.get("isCompactSummary"):
        return [{"type": "notice", "text": COMPACTED}]
    if etype == "user":
        content = (entry.get("message") or {}).get("content")
        blocks = content if isinstance(content, list) else []
        results = [b for b in blocks
                   if isinstance(b, dict) and b.get("type") == "tool_result"]
        if results:
            out = []
            for block in results:
                inner = block.get("content")
                if isinstance(inner, list):
                    text = "\n".join(
                        part.get("text", "") for part in inner
                        if isinstance(part, dict) and part.get("type") == "text")
                else:
                    text = inner if isinstance(inner, str) else ""
                out.append({
                    "type": "tool_result",
                    "id": block.get("tool_use_id") or "",
                    "ok": not block.get("is_error"),
                    "text": _clip(text),
                })
            return out
        injected = injected_events(_message_text(entry))
        if injected is not None:
            return injected
        if _is_prompt(entry):
            event = {"type": "user", "text": _speech(_message_text(entry))}
            shown = chat_pictures.from_blocks(blocks) if pictures else []
            if shown:
                event["pictures"] = shown
            return [event]
        return []

    if etype == "assistant":
        out = []
        for block in (entry.get("message") or {}).get("content") or []:
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            if kind == "text" and block.get("text"):
                out.append({"type": "text", "text": _speech(block["text"])})
            elif kind == "thinking" and block.get("thinking"):
                out.append({"type": "thinking", "text": _speech(block["thinking"])})
            elif kind == "tool_use":
                args = block.get("input") if isinstance(block.get("input"), dict) else {}
                out.append({
                    "type": "tool",
                    "id": block.get("id") or "",
                    "name": block.get("name") or "tool",
                    "summary": _tool_summary(args),
                    "input": _clip(json.dumps(args, ensure_ascii=False, indent=2)),
                })
        return out

    return []


def _speech(text) -> str:
    """A turn of the conversation itself, whole. Never cut for display:
    see ``MAX_TEXT``."""
    return str(text or "")


def _clip(text: str) -> str:
    """A copy for the SCREEN, cut on a boundary and saying how much is
    hidden (`textclip.shown`). The transcript on disk is whole."""
    return textclip.shown(str(text or ""), MAX_TEXT)


def _tool_summary(args: dict) -> str:
    # Same idea as chat_session.tool_summary, kept here so this module can be
    # read (and tested) without importing the live-session machinery.
    for key in ("file_path", "path", "pattern", "command", "url", "query",
                "entity_id", "prompt", "description", "notebook_path"):
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip().splitlines()[0][:200]
    for value in args.values():
        if isinstance(value, str) and value.strip():
            return value.strip().splitlines()[0][:200]
    return ""
