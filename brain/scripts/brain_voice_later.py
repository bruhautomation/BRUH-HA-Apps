#!/usr/bin/env python3
"""A voice conversation from one turn to the next, and an answer given later.

A spoken request gets its answer in the turn, or, when the work outlasts
what a person waits for, a promise in the turn and the answer when it is
done. Both voice paths (`integrations/assist-worker-pool.py`, which imports
this, and `integrations/assist-listener.sh`, which runs it) need the same
two things for that, so both are here.

**What the next turn has to know.** `sessions/<conversation>` holds the
Claude session the next turn resumes. That session is a transcript, and a
transcript that ends in a request nobody answered reads as work to carry on
with. So a request that was stopped leaves a note beside the session, and
the next turn is told it is over (`brain_voice_context.carry_over` words
it). A request handed to the background takes its session with it: the
conversation goes on in a new one, told what is still being worked on, and
later what came of it. The file is one line, the session id, as it always
was, and a second with the notes only while there are any; clearing the
conversation removes both, because it removes the file.

**How a late answer reaches the person** is the panel's to decide
(`POST /api/voice/answer`: the speaker that was asked, the phone, or a
notification in Home Assistant), because the quiet hours, the protected
list and the notify target are the panel's. This only hands it over, with
the key of the panel's that a voice run is never given.

Stdlib only.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request

# How long a request may go on once the person has been told they will hear
# later. Nobody is standing at the speaker any more, so it is the length of
# a job rather than of a pause; it still ends, because a run that hangs
# holds a whole Claude process.
LATER_LIMIT_S = int(os.environ.get("BRAIN_ASSIST_LATER_LIMIT", "600"))
# Past its limit and this, a job marked as being worked on is not: whatever
# ran it is gone.
WORKING_SLACK_S = 120

ASKED_MAX = 200
ANSWER_MAX = 600
MAX_NOTES = 4
KINDS = ("cut_off", "working", "finished")

PANEL_URL = os.environ.get("BRAIN_PANEL_URL", "http://127.0.0.1:8099")
KEY_FILE = os.environ.get("BRAIN_CONVERSATIONS_KEY_FILE",
                          "/run/brain-conversations.key")
KEY_HEADER = "X-Brain-Conversations"
# A panel that is starting is asked again for this long.
DELIVER_FOR_S = 180
DELIVER_EVERY_S = 5


# ---------------------------------------------------------------------------
# The conversation's file
# ---------------------------------------------------------------------------


def _line(value, cap: int) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= cap else text[: cap - 1].rstrip() + "…"


@contextlib.contextmanager
def _locked(path: str):
    """One writer at a time for the conversations' folder: the pool's
    threads, or the listener's processes. Without a lock where the
    filesystem has none, which is what this was before there were notes."""
    fd = None
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd = os.open(os.path.dirname(path), os.O_RDONLY)
        fcntl.flock(fd, fcntl.LOCK_EX)
    except OSError:
        pass
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)


def load(path: str) -> dict:
    """`{session, notes}` off the file; empty for one that is not there."""
    try:
        with open(path, encoding="utf-8") as fh:
            first, _sep, rest = fh.read(65536).partition("\n")
    except (OSError, UnicodeDecodeError):
        return {"session": "", "notes": []}
    session = "".join(c for c in first if c in "0123456789abcdef-")
    try:
        rows = json.loads(rest) if rest.strip() else []
    except ValueError:
        rows = []
    return {"session": session if len(session) == 36 else "",
            "notes": [n for n in rows if isinstance(n, dict)
                      and n.get("kind") in KINDS] if isinstance(rows, list) else []}


def _save(path: str, session: str, notes: list) -> None:
    """Never raises: a session that cannot be recorded starts fresh next
    turn instead of resuming, slower and still correct. Owner-only, for the
    person's words in the notes."""
    if not session and not notes:
        with contextlib.suppress(OSError):
            os.remove(path)
        return
    text = session
    if notes:
        text += "\n" + json.dumps(notes[-MAX_NOTES:], ensure_ascii=False)
    tmp = ""
    try:
        fd, tmp = tempfile.mkstemp(prefix=".", suffix=".tmp",
                                   dir=os.path.dirname(path))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except OSError:
        if tmp:
            with contextlib.suppress(OSError):
                os.unlink(tmp)


def _note(kind: str, asked: str, now: float, **more) -> dict:
    return {"kind": kind, "asked": _line(asked, ASKED_MAX), "at": int(now), **more}


def begin(path: str, job: str = "", now: float | None = None) -> dict:
    """`{session, notes, seen}` for the turn about to run: the session to
    resume ("" for none), what to tell it, and everything the file held, to
    hand back to `end`. `job` is this turn's own id, never news to itself."""
    now = time.time() if now is None else now
    state = load(path)
    notes = []
    for note in state["notes"]:
        if job and note.get("job") == job:
            continue
        if note["kind"] == "finished" and note.get("session") == state["session"]:
            continue        # the session being resumed is the one that did it
        if note["kind"] == "working" and \
                now - float(note.get("at") or 0) > LATER_LIMIT_S + WORKING_SLACK_S:
            note = {**note, "kind": "cut_off"}
        notes.append(note)
    return {"session": state["session"], "notes": notes, "seen": state["notes"]}


def hand_off(path: str, job: str, asked: str, now: float | None = None) -> None:
    """A turn went to the background and its session with it: the next turn
    starts another, and is told this one is being worked on."""
    now = time.time() if now is None else now
    with _locked(path):
        _save(path, "", load(path)["notes"] + [_note("working", asked, now, job=job)])


def end(path: str, session: str, asked: str, seen: list, error: bool = False,
        job: str = "", answer: str = "", now: float | None = None) -> bool:
    """A turn is over: keep the session it ran in, and what the next one is
    to be told. `job` when it had been handed off. Returns whether `session`
    is the conversation's now; not when the conversation went on in another
    while a handed-off job ran, which is then left word of what came of it,
    nor when it was cleared meanwhile."""
    now = time.time() if now is None else now
    with _locked(path):
        state = load(path)
        if job and not any(n.get("job") == job for n in state["notes"]):
            return False
        # What this turn was told is not told again, unless it failed and
        # may never have read it.
        gone = [] if error else [
            n for n in seen or [] if isinstance(n, dict)
            and (n.get("kind") != "working"
                 or now - float(n.get("at") or 0) > LATER_LIMIT_S + WORKING_SLACK_S)]
        notes = [n for n in state["notes"]
                 if n not in gone and not (job and n.get("job") == job)]
        moved_on = bool(job and state["session"])
        if error:
            notes.append(_note("cut_off", asked, now))
        elif job:
            notes.append(_note("finished", asked, now, session=session,
                               answer=_line(answer, ANSWER_MAX)))
        _save(path, state["session"] if moved_on else session or state["session"],
              notes)
        return not moved_on


# ---------------------------------------------------------------------------
# The late answer
# ---------------------------------------------------------------------------


def _key() -> str:
    try:
        with open(KEY_FILE, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def deliver(asked: str, text: str, satellite: str = "", person: str = "") -> str:
    """Hand one late answer to the panel. "" once it has it, else why not.
    `person` is the `person.*` who asked, where Home Assistant knew.

    Asked again only while the panel cannot have taken it (nothing is
    listening yet, or it says it is starting): a request that was sent and
    not answered may have been spoken, and is not sent twice.
    """
    body = json.dumps({"asked": str(asked or ""), "text": str(text or ""),
                       "satellite": str(satellite or ""),
                       "person": str(person or "")}).encode()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    give_up = time.time() + DELIVER_FOR_S
    while True:
        request = urllib.request.Request(
            f"{PANEL_URL}/api/voice/answer", data=body, method="POST",
            headers={"Content-Type": "application/json", KEY_HEADER: _key()})
        try:
            with opener.open(request, timeout=30) as response:
                response.read()
            return ""
        except urllib.error.HTTPError as exc:
            why, again = f"the panel answered HTTP {exc.code}", exc.code == 503
        except urllib.error.URLError as exc:
            why = f"the panel did not answer: {exc.reason}"
            again = isinstance(exc.reason, ConnectionRefusedError)
        except OSError as exc:
            why, again = f"the panel did not answer: {exc}", False
        if not again or time.time() >= give_up:
            return why
        time.sleep(DELIVER_EVERY_S)


def _cli(argv: list[str]) -> int:
    """The listener's door: `begin PATH`, and `hand-off PATH`, `end PATH`
    and `deliver` with their arguments as a JSON object on stdin."""
    verb, path = (argv + ["", ""])[:2]
    if verb == "begin" and path:
        json.dump(begin(path), sys.stdout)
        return 0
    if verb not in ("hand-off", "end", "deliver") or (verb != "deliver" and not path):
        print("usage: brain_voice_later.py begin|hand-off|end PATH | deliver",
              file=sys.stderr)
        return 2
    try:
        given = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        given = None
    if not isinstance(given, dict):
        return 1
    said = {k: str(given.get(k) or "") for k in
            ("asked", "job", "session", "answer", "text", "satellite", "person")}
    if verb == "hand-off":
        hand_off(path, said["job"], said["asked"])
    elif verb == "end":
        end(path, said["session"], said["asked"], given.get("seen") or [],
            error=given.get("error") is True, job=said["job"], answer=said["answer"])
    else:
        why = deliver(said["asked"], said["text"], said["satellite"],
                      said["person"])
        if why:
            print(why, file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
