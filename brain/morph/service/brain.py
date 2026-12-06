"""brAIn, reached the way BRight reaches it: a file in its task folder.

Morph runs in brAIn's own container since brAIn 4.0, and still asks brAIn
through the task folder: a Tell is a Claude run with brAIn's full grant, and
the automation listener is the one place those runs are made, claimed and
supervised.

brAIn's automation listener watches ``/config/.brain/tasks``, claims a task
by RENAMING it, runs Claude Code in ``/config`` with its tools, and writes
``/config/.brain/task_results/<id>.json`` back: ``{id, result, status,
data?, error?}``. That is the whole contract, and it is the one
``brain.run_task`` and BRight's director already ride, so Morph adds no
second door into brAIn and asks for no second login.

What Morph adds is the HEALTH of that door, because the folder outlives the
listener that made it (`bright/panel/director_check.py` is the reason this
paragraph exists): a brAIn that is stopped looks exactly like a working one
until a wait expires. So a task that nothing claims within ``CLAIM_GRACE_S``
is reported as "nothing is listening", by name, with the switch to turn on —
never left to time out as if brAIn were merely slow.
"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

import paths
import settings

CLAIM_GRACE_S = 30
# Who sent a task, as brAIn reads it (its chat lists Morph's under Morph).
ORIGIN = "morph"
POLL_S = 1.0


def tasks_dir() -> Path:
    return paths.BRAIN_SHARED / "tasks"


def results_dir() -> Path:
    return paths.BRAIN_SHARED / "task_results"


def installed() -> bool:
    return paths.BRAIN_SHARED.is_dir()


def available() -> bool:
    return tasks_dir().is_dir()


def status() -> dict:
    """What the Settings view says about brAIn, and why."""
    if not installed() or not available():
        return {"state": "off", "sentence": "brAIn's Automation integration is off, so nothing "
                "picks up the dashboard's requests. Turn on “Automation integration” in "
                "brAIn's configuration."}
    last = paths.read_json(paths.SHARED / "brain_seen.json", {}) or {}
    return {"state": "ok", "sentence": "brAIn is ready.", "last_answer_at": last.get("at")}


NAME_MAX = 60


def who() -> str:
    """The household's name for the assistant, from brAIn's personality
    (``/config/.brain/personality.json``), or "brAIn" without one. Morph's
    own words — the steps a Tell or a conversation shows — use it, so the
    assistant has one name wherever it is looked at (#452). With Personality
    switched off in brAIn (⚙ › Features) it is "brAIn", as everywhere else;
    switches never written leave it on (`personality.enabled`'s rule)."""
    if settings.features().get("personality") is False:
        return "brAIn"
    data = paths.read_json(paths.BRAIN_SHARED / "personality.json", {})
    name = " ".join(str(data.get("name") or "").split()) if isinstance(data, dict) else ""
    return name[:NAME_MAX] or "brAIn"


def new_id(prefix: str = "morph") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def submit(task_id: str, prompt: str, *, schema: dict | None = None, tools: str = "full",
           timeout: int = 900, model: str = "", scheduled: bool = False,
           memory: bool = False, person_words: str | None = None,
           kind: str = "", session_id: str = "", thread: bool = False) -> None:
    """Hand brAIn one task. Written to a scratch name and renamed, because
    the listener globs ``*.json`` and must never read half a file.

    ``kind="conversation"`` is Ask's: brAIn answers as its chat would, on
    the chat channel, resuming ``session_id`` when it is given.

    ``person_words`` is what a person actually asked, apart from the prompt
    Morph wrote around it: brAIn's action gate judges a change against a
    person's words, and Morph's own instructions are not those. A Tell
    always carries the key (empty when nobody typed anything); a learning
    pass, which changes nothing, carries none.

    ``origin`` is on every task: it is how brAIn tells a conversation Morph
    started from the person's own without reading the prompt's wording.

    ``thread=True`` is a card's variants round (versions.py): not a
    conversation and no wider reach, but it resumes ``session_id`` and
    answers with the session it ended in, so every round on one card is
    one thread brAIn remembers."""
    task = {"id": task_id, "prompt": prompt, "ts": int(time.time()), "timeout": int(timeout),
            "source": "morph", "origin": ORIGIN, "tools": tools}
    if person_words is not None:
        task["person_words"] = str(person_words)
    if schema:
        task["schema"] = schema
    if model:
        task["model"] = model
    if scheduled:
        task["scheduled"] = True
    if memory:
        task["memory"] = True
    # A conversation (vision §13.4): brAIn's chat, which may continue — the
    # listener resumes `session_id` and answers with the session it used.
    if kind == "conversation":
        task["kind"] = "conversation"
    elif thread:
        task["thread"] = True
    if session_id and (kind == "conversation" or thread):
        task["session_id"] = str(session_id)[:80]
    tdir = tasks_dir()
    scratch = tdir / f".{task_id}.tmp"
    scratch.write_text(json.dumps(task), encoding="utf-8")
    scratch.replace(tdir / f"{task_id}.json")


def claimed(task_id: str) -> bool:
    return not (tasks_dir() / f"{task_id}.json").exists()


def result(task_id: str) -> dict | None:
    path = results_dir() / f"{task_id}.json"
    data = paths.read_json(path)
    if not isinstance(data, dict):
        return None
    try:
        path.unlink()
    except OSError:
        pass  # the listener may have tidied it already; the answer is in hand
    paths.write_json(paths.SHARED / "brain_seen.json", {"at": time.time()})
    return data


def withdraw(task_id: str) -> bool:
    """Take back a task nothing claimed, so it does not run an hour later
    against a dashboard that has moved on."""
    try:
        (tasks_dir() / f"{task_id}.json").unlink()
        return True
    except OSError:
        return False


def answer_data(res: dict) -> tuple[dict | None, str, str]:
    """(validated object, text, error code) out of a result file."""
    if res.get("status") != "completed":
        return None, str(res.get("result") or ""), str(res.get("error") or "failed")
    data = res.get("data")
    text = str(res.get("result") or "")
    if not isinstance(data, dict):
        # A CLI too old for --json-schema answers in prose; take the first
        # JSON object in it rather than nothing.
        data = _first_object(text)
    return data, text, ""


def _first_object(text: str) -> dict | None:
    start = text.find("{")
    while start >= 0:
        depth = 0
        for i in range(start, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    try:
                        obj = json.loads(text[start:i + 1])
                        if isinstance(obj, dict):
                            return obj
                    except ValueError:
                        break
                    break
        start = text.find("{", start + 1)
    return None
