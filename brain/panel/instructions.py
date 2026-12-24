"""Every instruction brAIn gives Claude, in one place you can read and change.

brAIn sends Claude a dozen different prompts (the chat's identity, the card
contract, the first look, the investigation, the fix plan, the interpreter…)
and reads a handful of files (the generated /config/CLAUDE.md, Morph's
AGENTS.md and LEARNED.md, memory). They used to live in Python constants and
nowhere a person could see them, so "it found some old instruction that
overrides what I told it" had no answer short of reading the source.

This module is the inventory and the override layer:

- ``CATALOG`` names every prompt by a key, says in a sentence what it is for
  and which module attributes carry it. The list is written by hand on
  purpose: a prompt is named here because somebody decided a person should
  be able to read it, and ``tests/test_instructions.py`` fails on a key whose
  attribute no longer exists.
- An override is a file, ``/config/.brain/instructions/<key>.md``. Saving one
  (from ⚙ › Instructions, or by Claude editing the file in the terminal)
  replaces the text every later run is sent: ``apply`` sets the attribute on
  each module that carries it, so a run reads the new words the next time it
  is built. Deleting the file puts the shipped text back.
- The shipped text of every prompt is exported to ``builtin/<key>.md`` beside
  the overrides, read-only by convention, so Claude in the terminal can read
  what brAIn sends without the source.
- An override must keep every placeholder the shipped text has (``{text}``,
  ``%(name)s``): a template missing one fails at the run that formats it,
  which is far from the save that broke it. ``check`` refuses such a save.
- An override is a person's own text and nothing changes it but their Save,
  so an update that rewrites the shipped prompt goes past it. ``base.json``
  keeps the shipped text each override was written against, and ``changes``
  is what the shipped text gained and lost since.

Nothing here raises into a caller: an override that cannot be read is the
shipped text, and the reason is in ``state()``.
"""
from __future__ import annotations

import contextlib
import difflib
import importlib
import json
import logging
import os
import re
import sys
import threading
import time
from pathlib import Path

import atomic_write

log = logging.getLogger("brain.instructions")

DIR = Path(os.environ.get("BRAIN_INSTRUCTIONS_DIR", "/config/.brain/instructions"))
BUILTIN = "builtin"
MAX_CHARS = 60_000
_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,48}$")
_PLACEHOLDER_RE = re.compile(r"%\([a-z_]+\)s|\{[a-z_]+\}")

# group → the order the groups are listed in.
GROUPS = ("Conversation", "Cards", "Watching the house", "Fixing", "Messages",
          "Upkeep", "Development")

# key: (title, group, what it is for, [(module, attribute), …])
CATALOG: dict[str, tuple[str, str, str, list[tuple[str, str]]]] = {
    "chat_identity": (
        "Who brAIn is in a conversation", "Conversation",
        "Appended to Claude Code's own prompt in the terminal, a card's " +
        "conversation and every window opened by pressing and holding.",
        [("server", "CHAT_IDENTITY")]),
    "interpret": (
        "Reading what somebody typed", "Conversation",
        "Decides what a sentence on the ask bar, a phone reply or a Repairs " +
        "box means: a question, a rule, an ending for a card.",
        [("interpret", "SYSTEM")]),
    "ai_task": (
        "Answering Home Assistant's AI Task", "Conversation",
        "What brAIn is told when an automation or a Suggest with AI button " +
        "asks it for a text or for data.",
        [("engine", "AI_TASK_SYSTEM")]),
    "card_snapshot": (
        "Writing a card from the whole home", "Cards",
        "Used when Model & usage › Advanced is set to Snapshot.",
        [("categories", "SYSTEM_PROMPT"), ("server", "SYSTEM_PROMPT")]),
    "card_search": (
        "Writing a card", "Cards",
        "How an insight card looks things up in your home and what it says.",
        [("categories", "ANALYST_SYSTEM"), ("server", "ANALYST_SYSTEM")]),
    "first_look": (
        "The first look", "Watching the house",
        "Every few minutes: which of the new signals is worth anybody's " +
        "attention.",
        [("resident", "FIRST_LOOK_SYSTEM")]),
    "investigate": (
        "Looking into one thing", "Watching the house",
        "What a deeper look is told when one signal needs reading properly.",
        [("resident", "INVESTIGATE_SYSTEM")]),
    "situation": (
        "What the house is doing", "Watching the house",
        "The one line every look reads about the house right now.",
        [("situation", "SYSTEM")]),
    "fix_plan": (
        "Planning a fix", "Fixing",
        "Fix on a card: the read-only run that writes what Apply will change.",
        [("fixer", "PLAN_SYSTEM")]),
    "fix_apply": (
        "Making a fix", "Fixing",
        "Apply: the run that carries out the plan somebody approved.",
        [("fixer", "FIX_SYSTEM")]),
    "authoring": (
        "Writing an automation from a sentence", "Fixing",
        "Drafts the automation a typed rule asks for, before it is replayed.",
        [("authoring", "SYSTEM")]),
    "corrections": (
        "How far a correction reaches", "Fixing",
        "When somebody says a card is wrong: one device, a room, or the rule.",
        [("corrections", "SYSTEM")]),
    "brief": (
        "The morning brief", "Messages",
        "The paragraph sent to a phone on a morning there is something to say.",
        [("brief", "SYSTEM")]),
    "weekly": (
        "The weekly report", "Messages",
        "The week's report: what happened, and one thing to do.",
        [("weekly", "SYSTEM")]),
    "dispatch": (
        "When and how to notify", "Messages",
        "Decides whether a finding goes to a phone now, later or not at all, " +
        "and writes the line on the lock screen.",
        [("dispatch", "SYSTEM")]),
    "house_book": (
        "The house book", "Upkeep",
        "How this house works, written sentence by sentence from what brAIn " +
        "has read.",
        [("house_book", "SYSTEM")]),
    "house_pages": (
        "House pages", "Upkeep",
        "A page each about a few rooms, systems and devices, from what " +
        "brAIn knows about them.",
        [("house_pages", "SYSTEM")]),
    "tidy": (
        "Tidying names and rooms", "Upkeep",
        "Proposes better names and rooms for devices, as one table.",
        [("tidy", "SYSTEM")]),
    "memory_cleanup": (
        "Cleaning up memory", "Upkeep",
        "Proposes lines of memory that are wrong, stale or useless.",
        [("memory_cleanup", "SYSTEM")]),
    "upgrades": (
        "Should I update tonight", "Upkeep",
        "Reads a release's notes against this house's configuration.",
        [("upgrades", "SYSTEM")]),
    "sre": (
        "The overnight check", "Upkeep",
        "Reads the night's logs and names root causes, citing each record.",
        [("sre", "SYSTEM")]),
    "deep_review": (
        "Deep review", "Upkeep",
        "The pressed review of the whole house that files nothing.",
        [("deep_review", "SYSTEM")]),
    "devloop_look": (
        "What do you want to fix?", "Development",
        "Development mode: turns the owner's words into one issue.",
        [("devloop.streams", "LOOK_SYSTEM")]),
    "devloop_analyst": (
        "Looking for brAIn's own bugs", "Development",
        "Development mode: reads brAIn's evidence for gaps worth fixing.",
        [("devloop.streams", "ANALYST_SYSTEM")]),
    "devloop_design": (
        "Design review", "Development",
        "Development mode: reads the panel's pictures as a design lead.",
        [("devloop.streams", "DESIGN_SYSTEM")]),
}

# Files that ARE instructions, read where they are. `editable` False is a
# file something else writes (the context generator, the consolidator), so
# the editor shows it and says where it is changed instead.
FILES: dict[str, tuple[str, str, str, str, bool]] = {
    "claude_md": (
        "/config/CLAUDE.md", "Conversation",
        "What Claude reads first in every conversation. brAIn writes it at every " +
        "start, except your own notes, which are the next item.",
        "/config/CLAUDE.md", False),
    "claude_md_notes": (
        "Your notes in CLAUDE.md", "Conversation",
        "Anything you want every conversation to know. brAIn keeps this part " +
        "when it rewrites the rest of the file.",
        "/config/CLAUDE.md#notes", True),
    "memory": (
        "Memory", "Conversation",
        "What brAIn knows about this house. You can read it here. To change it, " +
        "tell brAIn or use Memory › Knowledge.",
        "/config/.brain/memory/memory.md", False),
    "morph_agents": (
        "Morph: how to change the dashboard", "Conversation",
        "What brAIn reads before it changes Morph.",
        "/config/morph/AGENTS.md", True),
    "morph_learned": (
        "Morph: what it has learned", "Conversation",
        "What Morph learned from how you use the dashboard.",
        "/config/morph/LEARNED.md", True),
}

NOTES_START = "<!-- bruh:user-notes:start -->"
NOTES_END = "<!-- bruh:user-notes:end -->"

_SHIPPED: dict[str, str] = {}
_APPLIED: dict[str, float] = {}
_ERRORS: dict[str, str] = {}
# An override and its base are written together: the scheduler's `sync`, a
# Save and a line correction come from different threads.
_LOCK = threading.RLock()


def _module(name: str):
    if name == "server":
        # run.sh starts the panel as a script, so the server is __main__ and
        # importing "server" would load a second copy nobody runs.
        mod = sys.modules.get("server")
        main = sys.modules.get("__main__")
        if mod is None and main is not None and hasattr(main, "CHAT_IDENTITY"):
            return main
    mod = sys.modules.get(name)
    if mod is None:
        mod = importlib.import_module(name)
    return mod


def _current(key: str) -> str | None:
    """The text a prompt's first carrier holds right now."""
    targets = CATALOG[key][3]
    try:
        value = getattr(_module(targets[0][0]), targets[0][1])
    except Exception:  # noqa: BLE001 — a module that will not import is a
        # prompt that cannot be shown, never a page that fails.
        return None
    return value if isinstance(value, str) else None


def shipped(key: str) -> str | None:
    """The text this release ships for a prompt, captured before any
    override was applied."""
    if key not in _SHIPPED:
        text = _current(key)
        if text is None:
            return None
        _SHIPPED[key] = text
    return _SHIPPED[key]


def override_path(key: str) -> Path:
    if not _KEY_RE.match(key or "") or key not in CATALOG:
        raise KeyError(key)
    return DIR / f"{key}.md"


def placeholders(text: str) -> set[str]:
    return set(_PLACEHOLDER_RE.findall(text or ""))


def check(key: str, text: str) -> str | None:
    """Why an override cannot be saved, or None."""
    if not isinstance(text, str) or not text.strip():
        return "An empty prompt would leave brAIn with nothing to go on — use Reset instead."
    if len(text) > MAX_CHARS:
        return f"That is {len(text):,} characters; the limit is {MAX_CHARS:,}."
    base = shipped(key)
    if base is not None:
        missing = sorted(placeholders(base) - placeholders(text))
        if missing:
            return ("These placeholders are filled in when the prompt is sent "
                    "and have to stay: " + ", ".join(missing))
    return None


def _set(key: str, text: str) -> None:
    for mod_name, attr in CATALOG[key][3]:
        try:
            setattr(_module(mod_name), attr, text)
        except Exception as exc:  # noqa: BLE001 — one carrier that will not
            # take it is said in state(), the others still do.
            _ERRORS[key] = f"{mod_name}.{attr}: {exc}"


def apply(key: str) -> bool:
    """Put the override for one key in force (or the shipped text when
    there is none). Returns whether an override is in force."""
    base = shipped(key)
    if base is None:
        return False
    path = override_path(key)
    _ERRORS.pop(key, None)
    try:
        text = path.read_text(encoding="utf-8")
        mtime = path.stat().st_mtime
    except FileNotFoundError:
        _set(key, base)
        _APPLIED.pop(key, None)
        return False
    except OSError as exc:
        _ERRORS[key] = f"could not read {path}: {exc}"
        _set(key, base)
        _APPLIED.pop(key, None)
        return False
    problem = check(key, text)
    if problem:
        _ERRORS[key] = problem
        _set(key, base)
        _APPLIED.pop(key, None)
        return False
    _set(key, text)
    _APPLIED[key] = mtime
    return True


def sync() -> list[str]:
    """Re-apply every override whose file changed (an edit in the terminal is
    picked up here). Cheap: a stat per key. Never raises."""
    changed = []
    for key in CATALOG:
        with _LOCK:
            try:
                mtime = override_path(key).stat().st_mtime
            except FileNotFoundError:
                mtime = None
                _drop_base(key)
            except OSError:
                mtime = None
            if mtime != _APPLIED.get(key) and (mtime is not None or key in _APPLIED):
                try:
                    if mtime is not None and key not in _bases():
                        # Written in the terminal against the text shipped now.
                        _keep_base(key, shipped(key), mtime)
                    apply(key)
                    changed.append(key)
                except Exception as exc:  # noqa: BLE001
                    _ERRORS[key] = str(exc)
    return changed


def apply_all() -> None:
    """Every override put in force, at start. Runs before `export_builtins`,
    so what the last start exported is still there for `_first_base`."""
    for key in CATALOG:
        try:
            apply(key)
        except Exception as exc:  # noqa: BLE001
            _ERRORS[key] = str(exc)
        with contextlib.suppress(OSError):
            _first_base(key)


def _write(key: str, text: str) -> None:
    problem = check(key, text)
    if problem:
        raise ValueError(problem)
    path = override_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write.write_text(path, text, mode=0o644)


def save(key: str, text: str) -> None:
    """A person's version of a prompt, written against today's shipped text."""
    with _LOCK:
        _write(key, text)
        seen(key)
        apply(key)


def override_lines(key: str) -> list[str]:
    """The lines of an override, or [] when there is none to read."""
    try:
        return override_path(key).read_text(encoding="utf-8").splitlines()
    except (KeyError, OSError):
        return []


def edit_lines(key: str, edits) -> bool:
    """Rewrite lines of an override: ``edits`` is ``[(line, new)]``, each
    applied to the first line that reads exactly ``line``, and a ``new`` of
    None takes that line out. An override left empty is removed (the
    shipped text is back). Whether any line changed. Never raises on a
    missing file."""
    lines = override_lines(key)
    changed = False
    for line, new in edits or ():
        wanted = str(line or "").strip()
        for i, have in enumerate(lines):
            if wanted and have.strip() == wanted:
                lines = (lines[:i] + ([] if new is None else [str(new)])
                         + lines[i + 1:])
                changed = True
                break
    if not changed:
        return False
    text = "\n".join(lines) + ("\n" if lines else "")
    if text.strip():
        # A correction of a line is not the household reading brAIn's text
        # again: the base stays, and so does the date the override is from.
        path = override_path(key)
        with _LOCK:
            was = path.stat()
            _write(key, text)
            with contextlib.suppress(OSError):
                os.utime(path, ns=(was.st_atime_ns, was.st_mtime_ns))
            apply(key)
    else:
        reset(key)
    return True


def drop_line(key: str, line: str) -> bool:
    """Take one line out of an override (`edit_lines`)."""
    return edit_lines(key, [(line, None)])


def reset(key: str) -> None:
    path = override_path(key)
    with _LOCK:
        try:
            path.unlink()
        except FileNotFoundError:
            pass  # no override to remove: Restore on the shipped text is a no-op
        _drop_base(key)
        apply(key)


# ------------------------------------- what changed under an override
#
# base.json: {key: {"text", "at", "older"}}. ``text`` is what brAIn shipped at
# ``at``. ``older`` says the override was already there then, so what the
# shipped text changed before ``at`` is not known and is said to be unknown.

_BASES: dict[str, dict] | None = None
# A list line starts a paragraph of its own: some prompts are one long list
# with no empty line in it.
_BLOCK_RE = re.compile(r"\n\s*\n|\n(?=\s*(?:[-*]|\d+[.)])\s)")
SAME_PARAGRAPH = 0.5   # how alike two paragraphs are to be one, reworded
NEAR_WORDS = 10        # unchanged words kept on each side of a change


def _bases() -> dict[str, dict]:
    global _BASES
    with _LOCK:
        if _BASES is None:
            try:
                data = json.loads((DIR / "base.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            _BASES = {k: v for k, v in (data if isinstance(data, dict) else {}).items()
                      if k in CATALOG and isinstance(v, dict)
                      and isinstance(v.get("text"), str)
                      and isinstance(v.get("at"), (int, float))}
        return _BASES


def _write_bases() -> None:
    """A copy that cannot be written costs the comparison after the next
    restart, never the save that asked for it."""
    try:
        atomic_write.write_text(DIR / "base.json", json.dumps(_bases()), mode=0o644)
    except OSError as exc:
        log.warning("could not keep a copy of brAIn's own prompt: %s", exc)


def _keep_base(key: str, text: str | None, at: float, older: bool = False) -> None:
    if text is None:
        return
    with _LOCK:
        _bases()[key] = {"text": text, "at": at, "older": older}
        _write_bases()


def _drop_base(key: str) -> None:
    with _LOCK:
        if _bases().pop(key, None) is not None:
            _write_bases()


def _first_base(key: str) -> None:
    """The base of an override found at start with none: written while brAIn
    was stopped, or by a release that kept no bases. What the last start
    exported is the text shipped until now, so an override newer than it was
    written against it; an older one is compared from there on."""
    try:
        saved = override_path(key).stat().st_mtime
    except FileNotFoundError:
        _drop_base(key)
        return
    if key in _bases():
        return
    last = DIR / BUILTIN / f"{key}.md"
    try:
        text, at = last.read_text(encoding="utf-8"), last.stat().st_mtime
    except (OSError, ValueError):
        text, at = shipped(key), time.time()
    older = saved < at
    _keep_base(key, text, at if older else saved, older)


def seen(key: str) -> None:
    """The household has today's shipped text in front of it: an override is
    compared with this one from now on."""
    if override_path(key).exists():
        _keep_base(key, shipped(key), time.time())


def _flat(text: str) -> str:
    return " ".join(text.split())


def behind(key: str) -> bool:
    """Whether the shipped text says something else than the one an override
    was written against. Lines broken elsewhere are not a change."""
    base = _bases().get(key)
    now = shipped(key)
    return bool(base and now is not None and override_path(key).exists()
                and _flat(base["text"]) != _flat(now))


def _alike(was: str, now: str) -> bool:
    m = difflib.SequenceMatcher(None, was.split(), now.split(), autojunk=False)
    # The quick figure is never under the real one and costs far less.
    return m.quick_ratio() >= SAME_PARAGRAPH and m.ratio() >= SAME_PARAGRAPH


def _parts(was: str, now: str) -> list[list[str]]:
    """A reworded paragraph as ``[["same"|"added"|"removed", words], …]``,
    with a long run nobody touched cut to the words beside the change."""
    a, b = was.split(), now.split()
    out: list[list[str]] = []
    ops = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    for n, (op, i1, i2, j1, j2) in enumerate(ops):
        if op == "equal":
            words = b[j1:j2]
            head = words[:NEAR_WORDS] if n else []
            tail = words[-NEAR_WORDS:] if n < len(ops) - 1 else []
            if len(words) > len(head) + len(tail) + 1:
                words = [*head, "…", *tail]
            out.append(["same", " ".join(words)])
            continue
        if i2 > i1:
            out.append(["removed", " ".join(a[i1:i2])])
        if j2 > j1:
            out.append(["added", " ".join(b[j1:j2])])
    return out


def changes(was: str, now: str) -> list[dict]:
    """What ``now`` says that ``was`` did not, by paragraph and in order:
    ``{"kind": "added"|"removed"|"changed", "text", "was", "after", "parts"}``.
    ``after`` is the paragraph an added one follows."""
    old = [b.strip("\n") for b in _BLOCK_RE.split(was) if b.strip()]
    new = [b.strip("\n") for b in _BLOCK_RE.split(now) if b.strip()]
    flat_old, flat_new = [_flat(b) for b in old], [_flat(b) for b in new]
    rows: list[dict] = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(
            None, flat_old, flat_new, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        left = i1
        for j in range(j1, j2):
            match = next((i for i in range(left, i2)
                          if _alike(flat_old[i], flat_new[j])), None)
            for i in range(left, match if match is not None else left):
                rows.append({"kind": "removed", "was": old[i]})
            row = {"kind": "added", "text": new[j], "after": new[j - 1] if j else ""}
            if match is not None:
                row.update(kind="changed", was=old[match],
                           parts=_parts(old[match], new[j]))
                left = match + 1
            rows.append(row)
        rows += [{"kind": "removed", "was": old[i]} for i in range(left, i2)]
    return rows


def _against(key: str) -> dict:
    """How an override stands against brAIn's own text: when it was saved,
    since when the two are compared, and whether they moved apart."""
    try:
        saved = override_path(key).stat().st_mtime
    except OSError:
        return {}
    base = _bases().get(key) or {"at": time.time(), "older": True}
    return {"saved": saved, "since": base["at"], "older": bool(base.get("older")),
            "behind": behind(key)}


def behind_count() -> int:
    """How many overrides are behind, for the ⚙ list."""
    return sum(1 for key in list(_bases()) if behind(key))


README = """# brAIn's instructions

Every prompt brAIn sends Claude, and the files Claude reads.

- `builtin/<key>.md` is what this release ships. It is rewritten at every
  start, so editing it changes nothing.
- `<key>.md` beside this file is an override. Write one (start from the
  builtin copy) and every later run of that kind is sent your text instead.
  Delete it to go back. ⚙ › Instructions in the panel is the same thing.
- `base.json` is what this add-on shipped when each override was written, so
  the panel can say what changed since. brAIn keeps it; leave it alone.
- Keep every placeholder in `{braces}` or `%(this)s` form: they are filled in
  when the prompt is sent.
"""


def export_builtins() -> int:
    """Write the shipped text of every prompt to builtin/, so Claude in the
    terminal can read it. Skipped where /config/.brain does not exist (a dev
    checkout). Returns how many were written."""
    if not DIR.parent.is_dir():
        return 0
    out = DIR / BUILTIN
    n = 0
    try:
        out.mkdir(parents=True, exist_ok=True)
        atomic_write.write_text(DIR / "README.md", README, mode=0o644)
        for key in CATALOG:
            text = shipped(key)
            if text is not None:
                atomic_write.write_text(out / f"{key}.md", text, mode=0o644)
                n += 1
    except OSError as exc:
        log.warning("could not export brAIn's prompts: %s", exc)
    return n


# ----------------------------------------------------------------- files

def _notes(text: str) -> str:
    start = text.find(NOTES_START)
    end = text.find(NOTES_END)
    if start < 0 or end < start:
        return ""
    return text[start + len(NOTES_START):end].strip("\n")


def read_file(key: str) -> dict:
    title, group, what, where, editable = FILES[key]
    path = Path(where.split("#")[0])
    try:
        text = path.read_text(encoding="utf-8")
        exists = True
    except FileNotFoundError:
        text, exists = "", False
    except OSError as exc:
        return {"text": "", "exists": False, "error": str(exc)}
    if where.endswith("#notes"):
        text = _notes(text)
    return {"text": text, "exists": exists}


def file_refusal(key: str, text: str) -> str | None:
    """Why `text` cannot be written to file `key`, in a sentence, or None."""
    title, group, what, where, editable = FILES[key]
    if not editable:
        return f"{title} is written by brAIn; {what}"
    if not isinstance(text, str) or len(text) > MAX_CHARS:
        return "That is too long to save here."
    path = Path(where.split("#")[0])
    if where.endswith("#notes"):
        try:
            whole = path.read_text(encoding="utf-8")
        except OSError:
            return f"{path} could not be read."
        start = whole.find(NOTES_START)
        end = whole.find(NOTES_END)
        if start < 0 or end < start:
            return "CLAUDE.md has no notes block yet; restart brAIn to have it written."
        return None
    if not path.parent.is_dir():
        return f"{path.parent} does not exist on this house."
    return None


def write_file(key: str, text: str) -> None:
    problem = file_refusal(key, text)
    if problem:
        raise ValueError(problem)
    where = FILES[key][3]
    path = Path(where.split("#")[0])
    if where.endswith("#notes"):
        whole = path.read_text(encoding="utf-8")
        start = whole.find(NOTES_START)
        end = whole.find(NOTES_END)
        body = text.strip("\n")
        whole = (whole[:start + len(NOTES_START)] + "\n"
                 + (body + "\n" if body else "") + whole[end:])
        atomic_write.write_text(path, whole)
        return
    atomic_write.write_text(path, text)


# ----------------------------------------------------------------- listing

def listing() -> list[dict]:
    rows = []
    for key, (title, group, what, targets) in CATALOG.items():
        rows.append({
            "key": key, "kind": "prompt", "title": title, "group": group,
            "what": what, "editable": True,
            "overridden": override_path(key).exists(),
            "path": str(DIR / f"{key}.md"),
            "builtin_path": str(DIR / BUILTIN / f"{key}.md"),
            "error": _ERRORS.get(key, ""), **_against(key),
        })
    for key, (title, group, what, where, editable) in FILES.items():
        rows.append({
            "key": key, "kind": "file", "title": title, "group": group,
            "what": what, "editable": editable, "overridden": False,
            "path": where.split("#")[0], "error": "",
        })
    order = {g: i for i, g in enumerate(GROUPS)}
    rows.sort(key=lambda r: (order.get(r["group"], 99), r["kind"] != "file"))
    return rows


def detail(key: str) -> dict:
    if key in CATALOG:
        base = shipped(key) or ""
        # A person's version is shown to them as they wrote it, also while it
        # is not in force: the shipped text in its place would be saved over it.
        try:
            mine = override_path(key).read_text(encoding="utf-8")
        except (OSError, ValueError):
            mine = None
        against = _against(key)
        if against.get("behind"):
            against["changes"] = changes(_bases()[key]["text"], base)
        return {"key": key, "kind": "prompt", "text": base if mine is None else mine,
                "shipped": base, "overridden": override_path(key).exists(), "editable": True,
                "placeholders": sorted(placeholders(base)),
                "path": str(DIR / f"{key}.md"), "error": _ERRORS.get(key, ""),
                **against}
    if key in FILES:
        title, group, what, where, editable = FILES[key]
        return {"key": key, "kind": "file", "editable": editable,
                "path": where.split("#")[0], **read_file(key)}
    raise KeyError(key)


__all__ = ["CATALOG", "DIR", "FILES", "GROUPS", "apply", "apply_all",
           "behind_count", "changes", "check", "detail", "export_builtins",
           "listing", "read_file", "reset", "save", "seen", "shipped", "sync",
           "write_file"]
