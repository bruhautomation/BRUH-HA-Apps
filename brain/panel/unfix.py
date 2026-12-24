"""Putting back what a fix changed — the durable undo behind a fixed card.

Every other undo in the panel is the toast's: `undo_store`, in memory, 300
seconds, a ring of 32, and it reverses a *row* — a finding settled, a key
in the ledger, a line queued for memory. That is the right shape for "I
misclicked", and it is the wrong shape entirely for the one press that
sends a tool-enabled Claude run at somebody's house. What a fix leaves
behind is **durable**: bytes in `/config`, an automation Home Assistant
has reloaded, a light that is off. Five minutes is not the window in
which somebody works out that a change was wrong, and a token that has
expired is an offer the panel cannot make.

So this one is a **button on the card, for as long as the row says
`fixed`** — the same span the card spends waiting for somebody to press
Got it. It reverses out of two files the run already writes, so there is
nothing new to keep true:

  * the **edit journal** (`/data/.brain/edits/`), which
    `scripts/brain-edit-snapshot.py` fills from the `PreToolUse` hook on
    every Write/Edit under `/config`, and which `brain undo` and
    `automation_writer` already read and revert. The reverter here is
    `automation_writer.revert` — not a copy of it — because two answers
    to "put this file back" is exactly the drift a second implementation
    always produces, and `brain undo` would then disagree with the panel
    about the same journal line.
  * the **action ledger** (`/config/.brain/actions.jsonl`), which
    `ha_mcp_server.record_action` appends to at the `call_service`
    chokepoint and `actions.read_ledger` reads.

**The files are put back and the service calls are LISTED.** That
asymmetry is the whole design and not a shortcut. A file has a snapshot:
the bytes before the edit are on disk, so putting them back is exact. A
service call has no such thing — `light.turn_off` at 3pm does not record
what the light was doing at 2:59, the house has moved on since, and
"reversing" one would mean brAIn guessing at a prior state and then
acting on the guess, unattended, in somebody's home. The honest answer is
to say what it did and let a person decide, which is also what makes the
line worth reading: *brAIn also called light.turn_off on light.hall
during the fix; that is not reversed.*

Three more rules.

**The window is the row's** (`fix_started`/`fix_ended`, stamped by the
server either side of the agent run). Both files are append-only and
stamped in epoch seconds, so "what did THIS fix change" is answerable
only as "what either of them recorded between these two instants" — which
is why the start is written to disk *before* the run is spawned rather
than being held in memory.

**Only the fix run's own edits are reverted.** The journal is shared: the
panel writes into it too (`automation_writer.TOOL`), and an accepted
proposal landing in the same minute is a different press with its own
undo. Keying on the hook's tool names is what keeps this button about the
fix. The cost is named rather than hidden — an edit the run made with a
shell command never reaches the hook at all, so it is in no journal and
cannot be put back by anything, which is why the card reports the number
of files it restored rather than claiming the house is as it was.

**Newest first**, so a file the run edited three times ends at the bytes
it held before the first of them. That is `brain undo --all-today`'s
order, for its reason.

**A file changed since is not put back whole.** Home Assistant's own
editor writes `automations.yaml`, so by the time somebody presses Undo the
file usually holds their work too. The copy of what brAIn left
(`automation_writer.note_after`) says which bytes are still brAIn's: a file
that still reads that way goes back exactly, a list of automations or
scenes goes back entry by entry (`automation_writer.take_back`), and
anything else is left alone and said.

Stdlib plus two panel modules (both stdlib-only), so the test suite can
import it without the add-on runtime. Nothing here reloads anything: the
reload is an `await` against Core and belongs to the server, so this
hands back the domains that need one.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import actions
import automation_writer

# The tools the PreToolUse hook journals. `automation_writer.TOOL`
# ("brain-panel") is deliberately absent: those lines are the panel's own
# writes, which belong to whichever press made them.
CLAUDE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")

# The faces a fix's own edits and calls are recorded under. A chat, a voice
# command or a timed action that ran while the fix did is not the fix's to
# put back. A row with no channel is one a fix wrote too: the run without a
# typed plan names none.
FIX_CHANNELS = ("", "fix")

# How long after its own journal line an edit may land. Only for an edit with
# no copy of what it left.
OUTSIDE_EDIT_S = 120

# Which reload a restored file needs, by file name. The two brAIn writes
# itself are read out of `automation_writer.TARGETS` rather than written
# down again, because a second copy of "scenes.yaml is reloaded by
# scene.reload" is a copy that drifts; the rest are Home Assistant's own
# default include names. A file that is not in here is REPORTED as
# needing a reload rather than being guessed at: calling the wrong
# domain's reload does nothing useful, and `homeassistant.reload_all` is
# a decision about the whole house that this button was not given.
RELOADS: dict[str, tuple[str, str]] = {
    str(spec["file"]): tuple(spec["reload"])          # type: ignore[misc]
    for spec in automation_writer.TARGETS.values()
}
RELOADS.setdefault("scripts.yaml", ("script", "reload"))
RELOADS.setdefault("groups.yaml", ("group", "reload"))

# The files that are a list of entries, each with an id.
LIST_FILES = frozenset(str(spec["file"])
                       for spec in automation_writer.TARGETS.values())

# What the card's `result` can hold about one undo. A fix that touched
# forty files is a sentence about forty files, not forty sentences.
MAX_LISTED = 12


def _index_path() -> Path:
    """The journal index, read at call time.

    `automation_writer` resolves `JOURNAL_DIR` from the environment at
    import, and a test points both halves somewhere else by assigning to
    the module. Reading it through the module rather than binding a copy
    is what makes that work here too.
    """
    return automation_writer.INDEX


def is_fixes_own(row: dict) -> bool:
    """Whether a journal line or a ledger row in a fix's window is the fix's
    rather than another face's that happened to run beside it."""
    return str(row.get("channel") or "").strip().lower() in FIX_CHANNELS


def _calls_made() -> set[str]:
    """The ids the edit hook wrote down once each edit was made."""
    try:
        return set(automation_writer.MADE.read_text(
            encoding="utf-8", errors="replace").split())
    except OSError:
        return set()


def never_made(entry: dict, made: set[str]) -> bool:
    """Whether this edit was refused or failed. The hook writes its line
    before a person is asked, so a line that names its call (``call``) is a
    change only once that call is among ``made`` (`_calls_made`)."""
    return bool(entry.get("call")) and entry["call"] not in made


def journal_entries(started: float, ended: float,
                    also: tuple | list | set = (),
                    everyone: bool = False) -> list[dict]:
    """The fix run's own edits inside the window, NEWEST FIRST.

    ``also`` names the journal stamps of edits the PANEL made for this same
    fix — a typed `edit_automation` op goes through `automation_writer`,
    whose lines carry `TOOL` rather than a hook's tool name — so the one
    Undo reverses both halves of one approved plan and nothing else the
    panel wrote in the same minute. ``everyone`` keeps every line instead,
    whoever wrote it. An edit that was `never_made` is not among them.

    A malformed line is skipped rather than taking the read down: the
    index is appended to by a hook running inside a process that can be
    killed mid-write, which is the same tolerance `brain undo` and
    `actions.read_ledger` apply to their own files.
    """
    if ended <= 0 or started <= 0 or ended < started:
        return []
    wanted = {round(float(t), 3) for t in also or ()
              if isinstance(t, (int, float))}
    out: list[dict] = []
    made = _calls_made()
    try:
        with open(_index_path(), "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(row, dict):
                    continue
                try:
                    ts = float(row.get("ts") or 0)
                except (TypeError, ValueError):
                    continue
                if not started <= ts <= ended:
                    continue
                tool = str(row.get("tool") or "")
                if not everyone and not (
                        is_fixes_own(row) if tool in CLAUDE_TOOLS
                        else tool == automation_writer.TOOL
                        and round(ts, 3) in wanted):
                    continue
                row["ts"] = ts
                if not never_made(row, made):
                    out.append(row)
    except OSError:
        return []
    out.sort(key=lambda r: r["ts"], reverse=True)
    return out


def service_calls(started: float, ended: float) -> list[dict]:
    """Every service call the fix made inside the window that may have
    changed something.

    `actions.read_ledger` is the reader — the ledger's writer is a
    different process running as a different user, and one reader is what
    keeps the wire format a contract rather than a guess.
    """
    if ended <= 0 or started <= 0 or ended < started:
        return []
    return [row for row in actions.read_ledger(started)
            if float(row.get("ts") or 0) <= ended and is_fixes_own(row)
            and not actions.changed_nothing(row)]


def call_line(row: dict) -> str:
    """One service call, in the words a person can act on.

    Names the entities it was aimed at, and an area or device target as
    the target it was — `actions._ledger_index`'s rule: resolving one
    needs the registries as they were at the time of the call, and a wrong
    expansion would tell somebody brAIn touched an entity it did not.
    """
    call = f"{row.get('domain', '?')}.{row.get('service', '?')}"
    where = [str(e) for e in (row.get("entities") or []) if str(e).strip()]
    if not where:
        target = row.get("target") or {}
        if isinstance(target, dict):
            where = [f"{k.replace('_id', '')} {v}" for k, v in target.items()]
    return f"{call} on {', '.join(where)}" if where else call


def note_left(started: float, ended: float, also=()) -> None:
    """Copy each file the fix edited as the fix left it, at the end of its
    run, for the newest edit of that file and only where nobody else edited
    it after: a later line's own copy already is that text. An edit that has
    its copy keeps it: a person may have saved the file since."""
    mine = {e["ts"] for e in journal_entries(started, ended, also)}
    seen = set()
    for entry in journal_entries(started, ended, everyone=True):
        path = str(entry.get("path") or "")
        if path not in seen and entry["ts"] in mine and not (
                automation_writer.SNAP_DIR
                / automation_writer.after_name(entry)).exists():
            automation_writer.note_after(entry)
        seen.add(path)


def _left_as(entry: dict, ended: float) -> str | None:
    """The file as this edit left it, or None when no copy says: its own,
    or for an edit without one the copy the next edit in the window took."""
    own = automation_writer._read_text(
        automation_writer.SNAP_DIR / automation_writer.after_name(entry))
    ts = float(entry.get("ts") or 0)
    if own is None and ended > ts > 0:
        later = [e for e in journal_entries(ts, ended, everyone=True)
                 if e["ts"] > ts and e.get("path") == entry.get("path")]
        if later:
            return automation_writer._read_text(
                automation_writer.SNAP_DIR / str(later[-1].get("snapshot")
                                                 or "-"))
    return own


def file_time(path, gone: int | None = 0) -> int | None:
    """A file's modification time in nanoseconds, ``gone`` without one."""
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return gone


def _copy_time(entry: dict) -> int | None:
    """The time the file had when this edit found it: 0 for no file, None
    when the copy that said so was pruned."""
    if not entry.get("existed"):
        return 0
    return file_time(automation_writer.SNAP_DIR
                     / str(entry.get("snapshot") or "-"), None)


def _undone_log() -> list[dict]:
    """Every line `_note_undone` wrote, oldest first."""
    rows = []
    try:
        with open(automation_writer.JOURNAL_DIR / "undone.jsonl", "r",
                  encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                    rows.append({"path": str(row["path"]),
                                 "ts": float(row["ts"]), "was": int(row["was"]),
                                 "now": int(row["now"]),
                                 "then": int(row.get("then") or 0)})
                except (ValueError, TypeError, KeyError, OverflowError):
                    continue
    except OSError:
        pass
    return rows


def _note_undone(entry: dict, was: int, whole: bool) -> None:
    """Write down that nothing of this edit is left, so History stops listing
    it as a change. Best-effort.

    ``was`` is the time the file had before the undo, and ``now`` the one the
    undo gave it. A file put back ``whole`` has the time its copy was taken
    with beside them, and keeps the new one: Home Assistant reads a YAML
    dashboard again only when its time is new.
    """
    path = str(entry.get("path") or "")
    row = {"path": path, "ts": entry.get("ts") or entry.get("journal_ts"),
           "was": was, "now": file_time(path)}
    if whole:
        row["then"] = _copy_time(entry)
    try:
        with open(automation_writer.JOURNAL_DIR / "undone.jsonl", "a",
                  encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------------------
# What brAIn undid by itself
# ---------------------------------------------------------------------------
#
# A write Home Assistant would not take, and a page file the page could not
# load, are put back with nobody pressing anything. Nothing of such a change
# is left to list, so the undo has a line of its own that History shows.

TOOK_BACK = "taken-back.jsonl"


def take_back(entry: dict, why: str, title: str = "") -> dict:
    """`put_back` for a change nobody asked to have undone, written down."""
    answer = put_back(entry)
    if answer.get("ok"):
        note_taken_back(str(entry.get("path") or ""), why, title=title)
    return answer


def note_taken_back(path: str, why: str, *, title: str = "",
                    was: int | None = None) -> None:
    """Write down that brAIn put `path` back by itself. ``was`` is the time
    the file had before, given by a caller that restored it another way than
    `put_back`: the edit that made it is then marked as undone here, and the
    conversation it came from is kept with the line. Best-effort."""
    row = {"at": time.time(), "path": path, "title": title,
           "why": " ".join(str(why or "").split())[:300]}
    if was is not None:
        edit = next((e for e in journal_entries(1, row["at"], everyone=True)
                     if os.path.normpath(str(e.get("path") or ""))
                     == os.path.normpath(path)), None)
        if edit:
            before = automation_writer._read_text(
                automation_writer.SNAP_DIR / str(edit.get("snapshot") or "-"))
            _note_undone(edit, was, whole=before == automation_writer._read_text(
                Path(path)))
            row["session"] = str(edit.get("session") or "")
    try:
        with open(automation_writer.JOURNAL_DIR / TOOK_BACK, "a",
                  encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
    except OSError:
        pass


def taken_back(since: float = 0.0) -> list[dict]:
    """Every such line from ``since`` on, oldest first."""
    rows = []
    try:
        with open(automation_writer.JOURNAL_DIR / TOOK_BACK, "r",
                  encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                    if float(row["at"]) >= since:
                        rows.append(row)
                except (ValueError, TypeError, KeyError):
                    continue
    except OSError:
        pass
    return rows


def changed_at(path: str) -> float | None:
    """When a file was last changed, None where there is none. One an undo put
    back was changed when its copy was, not when the undo wrote it."""
    now = file_time(path, None)
    if now is None:
        return None
    times: dict[int, int] = {}
    for row in _undone_log():
        if row["path"] == path and row["then"]:
            # A copy taken after an undo has that undo's time.
            times[row["now"]] = times.get(row["then"], row["then"])
    return times.get(now, now) / 1e9


def nothing_left(entries: list[dict]) -> set[float]:
    """The stamps of the edits History has nothing to list for: undone, or
    `never_made`. A line from before that could be told (no ``call``) goes by
    the clock: the file was as old after it as before it."""
    log, made = _undone_log(), _calls_made()
    out = {row["ts"] for row in log} | {
        entry["ts"] for entry in entries if never_made(entry, made)}
    was = {(row["path"], row["now"]): row["was"] for row in log}
    after: dict[str, int | None] = {}
    for entry in sorted(entries, key=lambda e: e["ts"], reverse=True):
        path, before = str(entry.get("path") or ""), _copy_time(entry)
        # What the next edit found, or what an undo since then replaced.
        seen, state = set(), after.get(path, file_time(path))
        while state is not None and state not in seen:
            seen.add(state)
            state = was.get((path, state))
        if before in seen and not entry.get("call"):
            out.add(entry["ts"])
        after[path] = before
    return out


def _changed_since(entry: dict, ended: float) -> bool:
    """For an edit with no copy of what it left: was the file written after
    brAIn's own write had landed?"""
    written = changed_at(str(entry.get("path") or ""))
    return written is not None and written > max(
        ended, float(entry.get("ts") or entry.get("journal_ts") or 0)
        + OUTSIDE_EDIT_S)


CHANGED_SINCE = ("it was changed after this, so brAIn left it alone. "
                 "`brain undo` in the terminal can still put the whole file "
                 "back as it was")


def put_back(entry: dict, ended: float = 0, stale: bool | None = None) -> dict:
    """Undo one edit without undoing what came after it.

    `automation_writer.revert`'s answer, plus ``left``: what in the file was
    changed since and so was left alone. ``stale`` is `_changed_since` asked
    before any of the file's edits were put back.
    """
    was = file_time(str(entry.get("path") or ""))
    text = automation_writer._read_text(Path(str(entry.get("path") or "")))
    left = _left_as(entry, ended)
    if left is None and text is not None and (
            _changed_since(entry, ended) if stale is None else stale):
        return {"ok": False, "error": CHANGED_SINCE}
    if text is None or left is None or text == left:
        answer = automation_writer.revert(entry)
        if answer.get("ok"):
            _note_undone(entry, was, whole=True)
        return answer
    before = automation_writer._read_text(
        automation_writer.SNAP_DIR / str(entry.get("snapshot") or "-"))
    target = Path(str(entry.get("path") or ""))
    merged = automation_writer.take_back(before, left, text) \
        if before is not None and automation_writer.in_config_tree(target) \
        and target.name in LIST_FILES else None
    if merged is None:
        return {"ok": False, "error": CHANGED_SINCE}
    text, back, kept = merged
    said = ", ".join(f"“{name}”" for name in kept[:MAX_LISTED])
    why = (f"{said} {'was' if len(kept) == 1 else 'were'} changed after "
           "this, so brAIn left "
           f"{'it' if len(kept) == 1 else 'them'} alone") if kept else ""
    if not back and kept:
        return {"ok": False, "error": why}
    if back:
        try:
            automation_writer.atomic_write.write_text(target, text)
        except OSError as exc:
            return {"ok": False, "error": f"could not restore {target}: {exc}"}
    if not kept:
        _note_undone(entry, was, whole=False)
    return {"ok": True, "path": str(target), "removed": False, "left": why}


def revert_edits(entries: list[dict], ended: float = 0) -> dict:
    """Put each journalled file back, newest first. Never raises.

    ``ended`` is when the run that made them finished, which is how a copy
    another edit took is known to be from inside it.

    Every entry is attempted even after one fails, because a half-undo
    that stopped at the first missing snapshot leaves a house in a state
    nobody chose — the remaining files are still the fix's, and the report
    names what could not be put back so the difference is visible.

    Returns `{restored, removed, failed, reloads}`: paths that were
    rewritten, paths that were deleted (the edit had created them),
    `(path, reason)` for each refusal, and the `(domain, service)` reloads
    the restored files ask for, deduped and in the order they were met.
    """
    restored: list[str] = []
    removed: list[str] = []
    failed: list[tuple[str, str]] = []
    reloads: list[tuple[str, str]] = []

    stale: dict[str, bool] = {}
    for entry in entries:
        path = str(entry.get("path") or "")
        if path not in stale:
            stale[path] = _changed_since(entry, ended)
        try:
            answer = put_back(entry, ended, stale[path])
        except Exception as exc:  # noqa: BLE001 — an undo must report, not raise
            answer = {"ok": False, "error": str(exc)[:200]}
        why = "" if answer.get("ok") else str(
            answer.get("error") or "brAIn could not put it back")
        why = why or str(answer.get("left") or "")
        if why and (path, why) not in failed:
            failed.append((path, why))
        if not answer.get("ok"):
            continue
        names = removed if answer.get("removed") else restored
        if path not in names:            # three edits of one file are one file
            names.append(path)
        pair = RELOADS.get(os.path.basename(path))
        if pair and pair not in reloads:
            reloads.append(pair)

    return {"restored": restored, "removed": removed, "failed": failed,
            "reloads": reloads}


def summary(result: dict, calls: list[dict]) -> str:
    """What the card says after an undo, in one block of prose.

    The two halves are reported separately and in those words, because
    *files put back* and *service calls made* are different claims and the
    person reading this is deciding whether anything is left to do. A
    window that held neither says so out loud rather than rendering as a
    success with nothing in it — `sweep_only`'s rule: a press always has
    an answer.
    """
    parts: list[str] = []
    back = len(result.get("restored") or []) + len(result.get("removed") or [])
    if back:
        names = [os.path.basename(p) for p in
                 (result.get("restored") or []) + (result.get("removed") or [])]
        shown = ", ".join(names[:MAX_LISTED])
        more = len(names) - MAX_LISTED
        parts.append(f"Put back {back} file{'s' if back != 1 else ''} the fix "
                     f"had changed: {shown}"
                     + (f", and {more} more." if more > 0 else "."))
    for path, reason in (result.get("failed") or [])[:MAX_LISTED]:
        parts.append(f"Could not put back {path}: {reason}")

    if calls:
        lines = [call_line(row) for row in calls[:MAX_LISTED]]
        more = len(calls) - MAX_LISTED
        parts.append(
            f"brAIn also made {len(calls)} service call"
            f"{'s' if len(calls) != 1 else ''} during the fix, and those are "
            "NOT reversed — a call records what was asked for, never what the "
            "entity was doing before it, so putting one back would be a guess: "
            + "; ".join(lines) + (f"; and {more} more." if more > 0 else "."))

    if calls and restorable(calls):
        parts.append("brAIn recorded what those entities were doing before "
                     "it changed them, so Restore, under the card's ⋯, can "
                     "set them back. You press it; brAIn never does that on "
                     "its own.")

    if not parts:
        return ("There was nothing to put back: this fix changed no files "
                "under /config and made no service calls, so undoing it "
                "changes nothing. The finding is back on the list.")
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Restoring what a service call changed — a press, never a timer
# ---------------------------------------------------------------------------
#
# The asymmetry above was right for a ledger that recorded what was ASKED
# for: putting a call back meant guessing the prior state. The ledger now
# records the before-state at the chokepoint (one state read per named
# entity, `ha_mcp_server._read_before` and `typed_fix.before_of`), so a
# restore is no longer a guess about the past — it is the past, read back.
# It is still never automatic: the house has moved on since, and only a
# person can say the recorded state is the one they want. Hence a button,
# per-entity answers, and four refusals.

# Domains Home Assistant can put back from a recorded state (each has a
# `reproduce_state`, which is what `scene.apply` drives, or its own services
# below). A sensor is a reading, not a setting, and is said rather than
# attempted.
RESTORABLE_DOMAINS = frozenset({
    "light", "switch", "fan", "cover", "climate", "media_player",
    "input_boolean", "input_number", "input_select", "input_text",
    "humidifier", "water_heater", "siren", "valve", "number", "select",
    "lock", "alarm_control_panel", "automation", "vacuum",
})
# Attributes a state carries that are not settings and must not be sent.
NOT_SETTINGS = frozenset({"friendly_name", "device_class"})
# A lamp reports its colour in every form at once, and its mode says which one
# it was set by. Without the mode Home Assistant takes the first form it finds,
# which turned a warm white lamp into an orange one; with a mode whose own form
# was not recorded it does nothing at all.
COLOR_OF_MODE = {"color_temp": "color_temp_kelvin", "hs": "hs_color",
                 "rgb": "rgb_color", "rgbw": "rgbw_color",
                 "rgbww": "rgbww_color", "xy": "xy_color",
                 "white": "brightness"}
# Restoring INTO these states would make a house less secure, so a restore
# never does it; it says so, and the person does it by hand if they mean it.
LESS_SECURE = {
    "lock": frozenset({"unlocked", "open", "opening", "unlocking"}),
    "alarm_control_panel": frozenset({"disarmed"}),
}
OPENING_COVER_CLASSES = frozenset({"garage", "door", "gate"})
COVER_OPEN = frozenset({"open", "opening"})


def _before_rows(calls: list[dict]) -> dict[str, dict]:
    """Per entity, the state before brAIn's FIRST call on it in the window.

    Oldest call first: a fix that turned a light off and then on again has
    two before-states, and only the first is how the house was."""
    out: dict[str, dict] = {}
    for row in sorted(calls or [], key=lambda r: float(r.get("ts") or 0)):
        before = row.get("before") if isinstance(row.get("before"), dict) else {}
        for eid in row.get("entities") or []:
            eid = str(eid)
            if eid in out:
                continue
            out[eid] = before.get(eid) if isinstance(before.get(eid), dict) \
                else {"missing": True}
    return out


def restorable(calls: list[dict]) -> bool:
    return any("state" in b for b in _before_rows(calls).values())


def restore_plan(calls: list[dict], protected=None,
                 honeytokens=()) -> dict:
    """What a restore would set, and why each refused entity is refused.

    `{"apply": {entity: {"state", **attributes}}, "refused": [(entity,
    reason)]}` — pure over the ledger rows and the two lists, so the route
    and the card ask one function.
    """
    patterns = automation_writer.protected_patterns(protected)
    tokens = {str(t).lower() for t in honeytokens or ()}
    apply: dict[str, dict] = {}
    refused: list[tuple[str, str]] = []
    for eid, before in _before_rows(calls).items():
        domain = eid.split(".", 1)[0]
        if eid.lower() in tokens or automation_writer.is_protected(eid, patterns):
            refused.append((eid, "it is protected, so brAIn will not change it"))
            continue
        if before.get("missing"):
            refused.append((eid, "brAIn did not record how it was before"))
            continue
        if before.get("unknown") or "state" not in before:
            refused.append((eid, "brAIn could not read how it was before"))
            continue
        state = str(before["state"])
        if state in ("unavailable", "unknown"):
            refused.append((eid, f"it was {state} before, which is not a "
                                 "state anything can be put back to"))
            continue
        if domain not in RESTORABLE_DOMAINS:
            refused.append((eid, "it is a reading, not something brAIn sets"))
            continue
        attrs = dict(before.get("attributes") or {})
        if COLOR_OF_MODE.get(attrs.get("color_mode"), "color_mode") not in attrs:
            attrs.pop("color_mode", None)
        if state in LESS_SECURE.get(domain, ()) or (
                domain == "cover" and state in COVER_OPEN
                and attrs.get("device_class") in OPENING_COVER_CLASSES):
            refused.append((eid, f"putting it back means it would be "
                                 f"{state}, which makes the house less secure "
                                 "— do that yourself if you mean it"))
            continue
        apply[eid] = {"state": state,
                      **{k: v for k, v in attrs.items()
                         if k not in NOT_SETTINGS}}
    return {"apply": apply, "refused": refused}


# Home Assistant has no `reproduce_state` for these two: `scene.apply` answers
# that it is fine and does nothing.
OWN_SERVICES = {
    "valve": {"open": "open_valve", "opening": "open_valve",
              "closed": "close_valve", "closing": "close_valve"},
    "siren": {"on": "turn_on", "off": "turn_off"},
}


def restore_calls(plan: dict) -> list[tuple[str, str, dict, list[str]]]:
    """The service calls that carry out a plan: `(domain, service, data,
    entities)`, one `scene.apply` and one call for each thing a scene cannot
    set."""
    scene, out = {}, []
    for eid, target in (plan.get("apply") or {}).items():
        domain = eid.split(".", 1)[0]
        if domain not in OWN_SERVICES:
            scene[eid] = target
            continue
        service = OWN_SERVICES[domain].get(str(target.get("state")))
        data = {"entity_id": eid}
        level = target.get("current_position")
        if domain == "valve" and isinstance(level, (int, float)) and 0 < level < 100:
            service, data["position"] = "set_valve_position", int(level)
        if service:
            out.append((domain, service, data, [eid]))
    if scene:
        out.insert(0, ("scene", "apply", {"entities": scene}, list(scene)))
    return out


def restore_report(plan: dict, after: dict[str, dict | None],
                   errors: dict[str, str] | None = None) -> list[dict]:
    """One line per entity: restored, or could not restore and why.

    Read off a state taken AFTER the call: Home Assistant accepting
    `scene.apply` is the request being taken, not the light being on.
    """
    rows = [{"entity_id": eid, "restored": False, "why": why}
            for eid, why in plan.get("refused") or []]
    for eid, target in (plan.get("apply") or {}).items():
        if eid in (errors or {}):
            rows.append({"entity_id": eid, "restored": False, "why":
                         f"Home Assistant refused it: {errors[eid]}"[:300]})
            continue
        now = after.get(eid)
        if not isinstance(now, dict):
            rows.append({"entity_id": eid, "restored": False,
                         "why": "brAIn could not read it afterwards"})
        elif str(now.get("state")) == str(target.get("state")):
            rows.append({"entity_id": eid, "restored": True,
                         "why": f"back to {target['state']}"})
        else:
            rows.append({"entity_id": eid, "restored": False,
                         "why": f"it now reads {now.get('state')}, not "
                                f"{target['state']}"})
    return rows


def restore_text(rows: list[dict]) -> str:
    ok = [r for r in rows if r["restored"]]
    bad = [r for r in rows if not r["restored"]]
    parts = []
    if ok:
        parts.append(f"Put back {len(ok)} "
                     f"entit{'y' if len(ok) == 1 else 'ies'}: "
                     + ", ".join(f"{r['entity_id']} ({r['why']})"
                                 for r in ok[:MAX_LISTED]) + ".")
    for r in bad[:MAX_LISTED]:
        parts.append(f"Could not restore {r['entity_id']}: {r['why']}.")
    return "\n".join(parts) or ("There was nothing recorded to put back.")


__all__ = ["CLAUDE_TOOLS", "MAX_LISTED", "RELOADS", "RESTORABLE_DOMAINS",
           "call_line", "changed_at", "file_time", "is_fixes_own", "journal_entries",
           "note_left", "note_taken_back", "nothing_left", "put_back",
           "restorable",
           "restore_calls", "restore_plan",
           "restore_report", "restore_text", "revert_edits", "service_calls",
           "summary", "take_back", "taken_back"]
