"""Changes brAIn made — every one, newest first, each with its own Undo.

The owner's words (#453): "One thing that's missing is a running list of all
the actions that brain has taken and changes it made. Each action should
have an undo button next to it. That way if something happens autonomously
it can easily be undone if necessary."

Everything brAIn changes was already written down; nothing READ it back as
one list. A file a run edited is a line in the edit journal
(`automation_writer.INDEX`, filled by the `PreToolUse` hook and by the
panel's own writes); a service call is a line in the action ledger
(`actions.read_ledger`); a name or room brAIn tidied is a batch in
`tidy.py`; a one-off automation is a row in `intents.py`; an approved plan
is a finding that says `fixed`. This module turns those into one list of
rows a person reads — what changed, on what, when, and from where — and
never invents a way to put any of them back:

  * a file edit is put back by `automation_writer.revert`, the reverter
    `brain undo` and a fix's Undo use (through `unfix.revert_edits`);
  * a service call is put back by the restore press over the before-state
    the chokepoint recorded (`unfix.restore_plan` / `restore_report`), with
    every one of its never-restored rules;
  * a tidy batch by `tidy.undo`, a one-off by the Remove it already has, and
    a plan-applied fix by its own `unfix` route.

A row that cannot be put back says WHY instead of offering a button, and
two rules make that honest rather than hopeful:

**Newest first, and only the newest of a pair can be undone.** Reverting an
older edit of a file puts back the bytes from before it — and with them
throws away every later edit. Restoring an older call's before-state over a
newer change is the same mistake on a light. So a row with a later change to
the same file or entity says to undo that one first.

**A file changed since brAIn wrote it is not brAIn's to put back.** The
journal records the bytes before an edit, not after, so the only evidence a
file was changed by somebody else is that it was written after brAIn's
write had landed (`OUTSIDE_EDIT_S`). Reverting it then would undo the
person's own edit, which is worse than not offering the press.

**Every call says whether it went through**: it did, it failed and why, or
nobody knows (`call_said`), and one that failed before it changed anything
offers no Undo and is no later change to what it named. The tries of one
scheduled step are one row. **What brAIn took back by itself is a row too**
(`unfix.taken_back`), in place of the edit it undid. **What one
run did in the Minecraft world is one row**: a day of play is thousands of
commands, and none of them is a thing in the house.

Pure over what it is handed: the server reads the stores and passes them
in, so the suite builds a house's history without a house.
"""
from __future__ import annotations

import os
import re

import actions
import automation_writer
import notify_kinds
import unfix

# How far back the list reaches. The tidy window is the longest any undo in
# the panel promises; a journal line older than that may have lost its
# snapshot to the hook's own prune.
CHANGES_DAYS = 30
# What one page of the list holds, and the most a request may ask for.
PAGE = 50
PAGE_MAX = 200
# Commands of one run further apart than this are two visits to the game.
GAME_GAP_S = 1800
# How long after brAIn's journal line its own write may land. A file whose
# modification time is later than this past the line, with no later line
# of brAIn's for it, was changed by somebody else.
OUTSIDE_EDIT_S = unfix.OUTSIDE_EDIT_S
# A panel write that belongs to an accepted suggestion is stamped this long
# before the suggestion is settled (write, reload, verify, then settle).
ACCEPT_MATCH_S = 120

# Where a change came from, in the words a person reads. The ledger and the
# journal carry the channel the process was started on (`BRAIN_CHANNEL`).
WHERE = {
    "chat": "from the chat",
    "terminal": "from the terminal",
    "connector": "from Claude, through the connector",
    "voice": "by voice",
    "fix": "from a fix you approved",
    "restore": "putting a change back",
    "healing": "overnight repair",
    "timed": "a scheduled event",
    "task": "an automation task",
    "card": "from a card",
    # The nightly step working the assistant's own list (`backlog.py`),
    # with the household's "Let … act without asking" on.
    "own_work": "overnight, on its own",
    # A line typed in Minecraft's chat, or a job one opened: the game's own
    # scope, and a grown-up who can ask for anything (⚙ › Minecraft).
    "minecraft": "from Minecraft",
    "minecraft_trusted": "from Minecraft",
}
# Service calls whose effect is a message: nothing on a device to put back.
MESSAGE_DOMAINS = frozenset({"notify", "persistent_notification", "tts"})

# What a call did, and what one that failed was to do.
VERB_WORDS = {
    "turn_on": ("Turned on", "turn on"), "turn_off": ("Turned off", "turn off"),
    "toggle": ("Toggled", "toggle"), "open_cover": ("Opened", "open"),
    "close_cover": ("Closed", "close"), "stop_cover": ("Stopped", "stop"),
    "open_valve": ("Opened", "open"), "close_valve": ("Closed", "close"),
    "lock": ("Locked", "lock"), "unlock": ("Unlocked", "unlock"),
    "set_temperature": ("Set the temperature of", "set the temperature of"),
    "set_hvac_mode": ("Changed the mode of", "change the mode of"),
    "select_option": ("Changed", "change"), "set_value": ("Set", "set"),
    "press": ("Pressed", "press"), "media_play": ("Played", "play"),
    "media_pause": ("Paused", "pause"), "media_stop": ("Stopped", "stop"),
    "volume_set": ("Set the volume of", "set the volume of"),
    "reload": ("Reloaded", "reload"), "apply": ("Put back", "put back"),
    "trigger": ("Ran", "run"),
    "cancel_hold": ("Ended the hold on", "end the hold on"),
}


def where_words(channel: str) -> str:
    return WHERE.get(str(channel or "").strip().lower(), "")


def where_of(row: dict) -> str:
    """Where a journal line or a ledger row came from, and — for one asked
    for in Minecraft — who asked (`by`, the MCP server's)."""
    words = where_words(row.get("channel"))
    by = row.get("by") if isinstance(row.get("by"), dict) else {}
    person = " ".join(str(by.get("person") or "").split())[:40]
    if person and words == WHERE["minecraft"]:
        return f"asked by {person} in Minecraft"
    return words


def _name(eid: str, names: dict) -> str:
    row = names.get(eid) if isinstance(names, dict) else None
    name = (row or {}).get("name") if isinstance(row, dict) else ""
    if name:
        return str(name)
    # An id the last checks pass never saw: its object id read aloud, never
    # the raw id in a sentence.
    obj = eid.split(".", 1)[-1] if "." in eid else eid
    return obj.replace("_", " ").strip() or eid


def _join(words: list[str], limit: int = 3) -> str:
    shown = words[:limit]
    more = len(words) - len(shown)
    if more > 0:
        return ", ".join(shown) + f" and {more} more"
    if len(shown) <= 1:
        return "".join(shown)
    return ", ".join(shown[:-1]) + " and " + shown[-1]


def _press(label: str, route: str, confirm: str = "",
           body: dict | None = None) -> dict:
    step = {"label": label, "route": route, "body": body or {}}
    if confirm:
        step["confirm"] = confirm
    return {"label": label, "steps": [step]}


def _row(rid: str, kind: str, title: str, at: float, where: str,
         press: dict | None = None, reason: str = "", said: str = "") -> dict:
    """``said`` is how it went, where the title does not say it all."""
    return {"id": rid, "kind": kind, "title": title, "at": int(at),
            "where": where, "press": press, "reason": "" if press else reason,
            "said": said, "deletable": False}


def _in_window(row: dict, windows: list[tuple[float, float]]) -> bool:
    """Whether a line belongs to a fix's row: made while it ran, and not by
    another face beside it (`unfix.is_fixes_own`), which has its own row."""
    ts = float(row.get("ts") or 0)
    return unfix.is_fixes_own(row) and any(a <= ts <= b for a, b in windows)


def call_title(row: dict, names: dict) -> str:
    domain = str(row.get("domain") or "")
    service = str(row.get("service") or "")
    things = [_name(str(e), names) for e in row.get("entities") or [] if e]
    # Only a call Home Assistant answered is said to have happened.
    lead = {"ok": "", "failed": "Failed"}.get(str(row.get("outcome")), "Tried")
    if notify_kinds.acts_in(f"{domain}.{service}") in MESSAGE_DOMAINS:
        return f"{lead} to send a message" if lead else "Sent a message"
    words = service.replace("_", " ") or "something in Home Assistant"
    done, to_do = VERB_WORDS.get(service) or (words.capitalize(), "")
    verb = done if not lead else \
        f"{lead} to {to_do}" if to_do else f"{lead}: {words}"
    if things:
        return f"{verb} {_join(things)}"
    target = row.get("target") if isinstance(row.get("target"), dict) else {}
    if target:
        scope = ", ".join(sorted(k.replace("_id", "") for k in target))
        return f"{verb} everything in a {scope}"
    return f"{verb} ({domain})" if domain else verb


def call_said(row: dict, failed_before: int = 0) -> str:
    """How a call went, in a sentence, "" for one that went through at once."""
    outcome = str(row.get("outcome") or "")
    if outcome == "ok":
        return f"It went through after {failed_before} failed " \
               f"{'try' if failed_before == 1 else 'tries'}." \
            if failed_before else ""
    if outcome == "failed":
        why = str(row.get("why") or "").strip().rstrip(".")
        tries = f"It failed {failed_before + 1} times" if failed_before \
            else "It failed"
        return f"{tries}: {why}." if why else f"{tries}."
    if outcome == "late":
        return ("Home Assistant did not answer in time, so brAIn does not "
                "know whether it went through.")
    if row.get("via") == "shell":
        return ("It was part of a command, and brAIn does not see what Home "
                "Assistant answered." if outcome else
                "The command it was in was refused or did not finish.")
    return "brAIn did not record whether it went through."


def game_rows(calls: list[dict], since: float) -> list[dict]:
    """One row for each visit to the Minecraft world: the commands of one
    run, or of one place that asked where no run is named, with no gap of
    `GAME_GAP_S` between them. A job telling brAIn how far it has got is
    not a command."""
    visits: list[list[dict]] = []
    current: dict[str, list[dict]] = {}
    for call in calls:                      # oldest first
        if call.get("domain") != "bruh_minecraft" or call["ts"] < since:
            continue
        key = str(call.get("run_id") or where_of(call))
        visit = current.get(key)
        if visit is None or call["ts"] - visit[-1]["ts"] > GAME_GAP_S:
            visit = current[key] = []
            visits.append(visit)
        visit.append(call)
    rows = []
    for visit in visits:
        n = len(visit)
        failed = sum(1 for c in visit if c.get("outcome") == "failed")
        sent: dict[str, int] = {}
        for call in visit:
            words = str(call.get("service") or "").replace("_", " ")
            words = {"rcon command": "console command"}.get(words, words)
            sent[words] = sent.get(words, 0) + 1
        most = sorted(sent.items(), key=lambda kv: -kv[1])
        reason = "What a command did in the game can't be put back from here."
        if n == 1:
            title = (f"{'Failed to send' if failed else 'Sent'} a command to "
                     f"Minecraft: {most[0][0]}")
        else:
            title = f"Sent {n} commands to Minecraft"
            if failed:
                title += f", {failed} of which failed"
            said = _join([f"{words} ({k})" if k > 1 else words
                          for words, k in most])
            reason = f"{said[:1].upper()}{said[1:]}. {reason}"
        rows.append(_row(f"game:{visit[0]['ts']:.6f}", "call", title,
                         visit[-1]["ts"], where_of(visit[-1]), reason=reason))
    return rows


def _step_of(call: dict) -> tuple:
    """Which scheduled step a call is a try of, () for any other call. The
    intervention names the event and which of its steps."""
    task = str(call.get("intervention") or "")
    return (task, call.get("domain"), call.get("service"),
            *sorted(map(str, call.get("entities") or []))) \
        if task and call.get("channel") == "timed" else ()


def edit_title(entry: dict) -> str:
    path = str(entry.get("path") or "")
    base = os.path.basename(path) or "a file"
    rel = path[len("/config/"):] if path.startswith("/config/") else base
    if not entry.get("existed"):
        return f"Created {rel}"
    return f"Edited {rel}"


def build(*, journal: list[dict], ledger: list[dict], fixes: list[dict],
          tidy_batches: list[dict], intents: list[dict],
          accepted: list[dict], names: dict | None = None,
          mtime=None, protected=None, honeytokens=(),
          now: float = 0.0, mc_jobs: list[dict] | None = None,
          kept=None, undone=frozenset(), took_back=()) -> list[dict]:
    """Every change, newest first, as History rows.

    ``mtime`` is ``path -> epoch | None`` (a file's modification time), and
    ``protected``/``honeytokens`` are the restore press's own refusals.
    ``kept`` is ``snapshot name -> bool``: copies are pruned sooner than rows.
    ``undone`` is the stamps of the edits that were put back, or were never
    made: they leave the list, as an undone tidy batch does.
    ``took_back`` is `unfix.taken_back`'s lines: what brAIn undid by itself.
    ``mc_jobs`` is the Minecraft companion's jobs (its jobs.json): one row
    for each that ended having changed the world, its Undo the faculty's.
    """
    names = names or {}
    since = now - CHANGES_DAYS * 86400
    rows: list[dict] = []

    # Plan-applied fixes: one row each, and everything that ran inside the
    # fix's window is that row's, because its Undo puts all of it back.
    windows: list[tuple[float, float]] = []
    for f in fixes or []:
        start = float(f.get("fix_started") or 0)
        end = float(f.get("fix_ended") or 0)
        if start <= 0 or end <= 0 or end < since:
            continue
        windows.append((start, end))
        title = f"Fixed: {str(f.get('text') or 'a problem').strip()}"
        rows.append(_row(
            f"fix:{int(f['ts'])}", "fix", title, end, WHERE["fix"],
            _press("Undo", f"/api/finding/{int(f['ts'])}/unfix",
                   "Puts back what this fix changed in your files and "
                   "reloads Home Assistant. Anything you changed since is "
                   "left alone. Devices it switched are listed, and putting "
                   "them back is a press of its own.")))

    # One-off automations brAIn wrote, and the suggestions you accepted.
    intent_ids = set()
    for row in intents or []:
        if row.get("status") == "refused" or not row.get("automation_id"):
            continue
        at = float(row.get("accepted_at") or 0)
        if at < since:
            continue
        intent_ids.add(str(row["automation_id"]))
        rows.append(_row(
            f"intent:{int(row['ts'])}", "intent",
            f"Added the one-off automation “{row.get('title') or 'a rule'}”",
            at, WHERE["card"],
            _press("Undo", f"/api/intent/{int(row['ts'])}/remove",
                   "Takes the automation out of automations.yaml and reloads "
                   "Home Assistant.")))
    accepts = [a for a in accepted or []
               if a.get("status") == "accepted"
               and float(a.get("settled_at") or 0) >= since]

    # The edit journal, newest first. A later line for the same path is
    # what makes an older one unsafe to put back on its own.
    newest_for: dict[str, float] = {}
    for entry in sorted(journal or [], key=lambda e: float(e.get("ts") or 0),
                        reverse=True):
        ts = float(entry.get("ts") or 0)
        if ts < since:
            continue
        path = str(entry.get("path") or "")
        tool = str(entry.get("tool") or "")
        # `settled_at` is whole seconds and the journal's stamp is not, so a
        # settle in the same second as its write reads up to a second early.
        # An accept is one write, the last line before it settled: any earlier
        # one is another accept's, or a fix's from the minute before.
        match = next((a for a in accepts
                      if -1 <= float(a.get("settled_at") or 0) - ts
                      <= ACCEPT_MATCH_S), None) \
            if tool == automation_writer.TOOL else None
        if match is not None:
            accepts = [a for a in accepts if a is not match]
        if ts in undone:
            continue
        # A suggestion accepted while a fix ran is its own row.
        if match is None and _in_window(entry, windows):
            # The fix's row says it, and it is still a later change to the
            # file for the lines under it.
            newest_for.setdefault(path, ts)
            continue
        where = where_of(entry)
        title = edit_title(entry)
        if tool == automation_writer.TOOL:
            where = WHERE["card"]
            if match is not None:
                if str(match.get("automation_id") or "") in intent_ids:
                    continue        # the one-off's own row says this
                title = f"Added “{match.get('title') or 'a suggestion'}”"
                if match.get("by") == "own_work":
                    title = str(match.get("title") or "a change")
                    where = WHERE["own_work"]
        later = newest_for.get(path)
        newest_for.setdefault(path, ts)
        reason = ""
        if entry.get("snapshot") and kept is not None \
                and not kept(str(entry["snapshot"])):
            reason = ("brAIn no longer has its copy of the file from before "
                      "this edit. It keeps them for "
                      f"{automation_writer.JOURNAL_DAYS} "
                      f"day{'' if automation_writer.JOURNAL_DAYS == 1 else 's'}"
                      ", or less when "
                      "they take too much room.")
        elif later is not None and later > ts:
            reason = ("A later change to this file is listed above — undo "
                      "that one first.")
        elif entry.get("existed") and not entry.get("snapshot"):
            reason = "brAIn kept no copy of the file from before this edit."
        elif mtime is not None:
            changed = mtime(path)
            if changed is not None and changed > ts + OUTSIDE_EDIT_S:
                reason = ("The file has been changed since, outside brAIn, "
                          "so putting brAIn's copy back would lose that "
                          "change. brain undo in the terminal can still "
                          "do it if you mean to.")
        press = None if reason else _press(
            "Undo", f"/api/changes/edit/{ts:.6f}/undo",
            "Puts this file back exactly as it was before this edit and "
            "reloads what reads it.")
        rows.append(_row(f"edit:{ts:.6f}", "edit", title, ts, where, press,
                         reason))

    # The action ledger, newest first, for the same reason. The game's calls
    # are a row a visit.
    newest_call: dict[str, float] = {}
    # What the newest call of a thing did not record: no Undo of it can lead
    # to the older ones.
    blind: set[str] = set()
    tried: dict[tuple, int] = {}
    calls = sorted((dict(r, ts=float(r.get("ts") or 0)) for r in ledger or []),
                   key=lambda r: r["ts"])
    rows += game_rows([c for c in calls if not _in_window(c, windows)], since)
    is_game = actions.ledger_file().is_game
    # One scheduled step's failed tries, counted under its newest one.
    folded = [_step_of(c) for c in calls if c.get("outcome") == "failed"]
    for call in reversed(calls):
        ts = call["ts"]
        if ts < since or is_game(call):
            continue
        entities = [str(e) for e in call.get("entities") or [] if e]
        if _in_window(call, windows):
            for e in entities:
                newest_call.setdefault(e, ts)
            continue
        step, failed = _step_of(call), call.get("outcome") == "failed"
        if failed and step in tried:
            continue
        before = 0
        if step:
            before = tried[step] = folded.count(step) - int(failed)
        title = call_title(call, names)
        where = where_of(call)
        said = call_said(call, before)
        for eid in call.get("entities") or []:  # an error's words name the id
            said = re.sub(rf"\b{re.escape(str(eid))}\b",
                          lambda _m, eid=str(eid): _name(eid, names), said)
        if actions.changed_nothing(call):
            rows.append(_row(f"call:{ts:.6f}", "call", title, ts, where,
                             reason="There is nothing to put back.", said=said))
            continue
        later = [e for e in entities if newest_call.get(e, 0) > ts]
        for e in entities:
            if e not in newest_call and not (call.get("before") or {}).get(e):
                blind.add(e)
            newest_call.setdefault(e, ts)
        reason = ""
        if notify_kinds.acts_in(f"{call.get('domain') or ''}."
                                f"{call.get('service') or ''}") \
                in MESSAGE_DOMAINS:
            reason = "A message cannot be unsent."
        elif not entities:
            reason = ("It named no single device, so there is no recorded "
                      "state to put back.")
        elif blind.intersection(later):
            reason = ("The same device was changed again after this, and "
                      "brAIn has no record of how it was then.")
        elif later:
            reason = ("A later change to the same device is listed above — "
                      "undo that one first.")
        else:
            plan = unfix.restore_plan([call], protected, honeytokens)
            if not plan["apply"]:
                why = (plan["refused"] or [("", "nothing was recorded")])[0][1]
                reason = f"It can't be put back: {why}."
        press = None if reason else _press(
            "Undo", f"/api/changes/call/{ts:.6f}/undo",
            "Puts each device back how brAIn recorded it before this change, "
            "then reads it again to check.")
        rows.append(_row(f"call:{ts:.6f}", "call", title, ts, where, press,
                         reason, said))

    # What brAIn undid by itself: the change it undid has no row of its own.
    for line in took_back or []:
        at = float(line["at"])
        what = str(line.get("title") or "")
        base = os.path.basename(str(line.get("path") or "")) or "a file"
        why = str(line.get("why") or "it did not work").rstrip(".")
        rows.append(_row(
            f"takenback:{at:.6f}", "takenback",
            f"Took back “{what}”" if what else f"Took back its change to {base}",
            at, "by itself", reason="The file is as it was before.",
            said=f"{why if why.startswith('brAIn') else why[:1].upper() + why[1:]}."))

    # Names and rooms brAIn tidied, one row per batch you applied.
    for batch in tidy_batches or []:
        at = float(batch.get("at") or 0)
        if at < since or batch.get("undone_at"):
            continue
        subjects = [_name(str(e.get("subject") or ""), names)
                    for e in batch.get("entries") or []]
        title = (f"Tidied the names and rooms of {_join(subjects)}"
                 if subjects else "Tidied names and rooms")
        rows.append(_row(
            f"tidy:{batch.get('id')}", "tidy", title, at, "from a tidy-up card",
            _press("Undo", f"/api/tidy/undo/{batch.get('id')}",
                   "Puts back each field that still holds what brAIn wrote. "
                   "A field you changed since is left alone.")))

    # Minecraft jobs that changed the world: one row each, its Undo putting
    # back every edit the job made (the faculty's `minecraft_job undo`).
    for job in mc_jobs or []:
        at = float(job.get("ended") or 0)
        if (at < since or job.get("status") not in ("done", "partial", "failed", "cancelled")
                or not job.get("edits")):
            continue
        person = " ".join(str(job.get("person") or "").split())[:40]
        where = f"asked by {person} in Minecraft" if person else WHERE["minecraft"]
        reason = ""
        if job.get("undone"):
            reason = "Everything it changed has already been put back."
        press = None if reason else _press(
            "Undo", f"/api/changes/mcjob/{job.get('id')}/undo",
            "Puts back every block this job changed in the world, newest first. "
            "A block somebody changed since is left as it is.")
        verb = "Made" if job.get("status") == "done" else "Partly made"
        title = f"{verb} “{str(job.get('title') or 'a job')[:80]}” in Minecraft"
        rows.append(_row(f"mcjob:{job.get('id')}", "mcjob", title, at, where, press,
                         reason))

    rows.sort(key=lambda r: r["at"], reverse=True)
    return rows


def label(name: str = "brAIn") -> str:
    """The History filter's name, with the household's name for the
    assistant (`personality.assistant_name`)."""
    return f"Changes {' '.join(str(name or '').split()) or 'brAIn'} made"


def page(rows: list[dict], limit: int = PAGE, before: float | None = None) -> dict:
    """One page of the list, newest first: `{rows, total, more}`. The first
    reaches down to the newest change that can be undone."""
    limit = max(1, min(int(limit or PAGE), PAGE_MAX))
    shown = [r for r in rows if before is None or r["at"] < before]
    if before is None:
        first = next((i for i, r in enumerate(shown) if r.get("press")), 0)
        limit = max(limit, min(first + 1, PAGE_MAX))
    # The next page starts at the second before this one's last row, so a
    # page never ends among changes made in one second.
    while limit < len(shown) and shown[limit]["at"] == shown[limit - 1]["at"]:
        limit += 1
    return {"rows": shown[:limit], "total": len(rows),
            "more": len(shown) > limit}


def find_journal(entries: list[dict], ts: float) -> dict | None:
    """The journal line a Changes row named, by its stamp."""
    for entry in entries or []:
        try:
            if abs(float(entry.get("ts") or 0) - float(ts)) < 1e-5:
                return entry
        except (TypeError, ValueError):
            continue
    return None


def find_call(calls: list[dict], ts: float) -> dict | None:
    for call in calls or []:
        try:
            if abs(float(call.get("ts") or 0) - float(ts)) < 1e-5:
                return call
        except (TypeError, ValueError):
            continue
    return None


__all__ = ["CHANGES_DAYS", "OUTSIDE_EDIT_S", "PAGE", "PAGE_MAX", "WHERE", "where_of",
           "build", "call_said", "call_title", "label", "edit_title", "find_call", "find_journal",
           "page", "where_words"]
