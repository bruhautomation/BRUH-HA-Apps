#!/usr/bin/env python3
"""What a voice turn did, read off the events the CLI printed.

A turn that stops before its answer (the time limit, a crash, a usage limit,
a closing message with nothing in it) had said only that "some of it may
have happened". The stream says more: each tool the turn called, and whether
an answer without an error came back. `Steps` keeps that, and `told` puts it
in a few plain sentences to be spoken: what was done, what came back with an
error, what had not come back, and what cannot be known (a command). It is
never the model's own account, and never a tool's name. `unsaid` is the one
place that says what a turn is answered with that closed without an error and
without closing words: most often a request that was done.

Both voice paths use it: the worker pool imports it, for its workers and its
one-shots, and the classic listener runs it over a file::

    brain_voice_steps.py read PRINTED STEPS   the words in place of the events
    brain_voice_steps.py told STEPS           what was done, as sentences
    brain_voice_steps.py unsaid STEPS PERSON  the error, what is recorded and
                                              the answer, a line each (`unsaid`)
    brain_voice_steps.py unchanged STEPS      status 0: it changed nothing

`read` ends with status 3 when the CLI closed the run as an error, and adds
the run's tool calls to those of the runs before it in STEPS. `unsaid` prints
nothing where there is nothing to say; PERSON is 1 when a person is waiting.

The words come from the panel's own tables (`consequence.calls_for`,
`changes.VERB_WORDS`), so a change is said as History says it. Stdlib only.
"""
from __future__ import annotations

import json
import os
import re
import sys

# The model's name on a line Claude Code wrote itself ("No response
# requested.", when a turn is resumed with nothing to say).
BY_THE_CLI = "<synthetic>"

UNKNOWN = "I cannot tell how far I got, so check before asking again."
CHECK = "Check before asking again."
NO_REPLY = "Sorry, I stopped without an answer."
# True of a look that came back and of one that did not.
LOOKED = "I went on to look something up, and stopped without saying more."
DONE = "Done."

# A word of an entity id that is a serial number, not a name to read aloud.
SERIAL_RE = re.compile(r"\b(?=(?:[a-z]*\d){3})\w{5,}")

# Tools that read, of the CLI's own. The house's are told apart by
# `consequence.GATED_MCP`; any other tool is one nothing here can describe.
READS = frozenset({"Read", "Glob", "Grep", "WebFetch", "WebSearch",
                   "TodoWrite", "ToolSearch"})
EDITS = frozenset({"Write", "Edit", "MultiEdit", "NotebookEdit"})
# Not gated, because they change nothing in a house, and still something done.
ALSO_DONE = frozenset({"send_notification", "offer_resolutions", "end_finding"})
MESSAGES = frozenset({"notify", "tts", "assist_satellite", "persistent_notification"})

# Service: (what was done, what was to be done), beside `changes.VERB_WORDS`.
MORE_WORDS = {
    "alarm_arm_away": ("armed", "arm"), "alarm_arm_home": ("armed", "arm"),
    "alarm_arm_night": ("armed", "arm"), "alarm_disarm": ("disarmed", "disarm"),
    "open": ("opened", "open"), "start": ("started", "start"),
    "volume_up": ("turned up", "turn up"),
    "volume_down": ("turned down", "turn down"),
    "set_percentage": ("set the speed of", "set the speed of"),
    "set_cover_position": ("set the position of", "set the position of"),
    "play_media": ("played something on", "play something on"),
}
# Tools that name no entity, with what they did it to.
TOOL_WORDS = {
    "send_notification": ("sent", "send", "a message"),
    "calendar_add": ("added", "add", "an event to the calendar"),
    "todo_edit": ("changed", "change", "a to-do list"),
}


def _tables():
    """The panel's `consequence` and `changes.VERB_WORDS`, found as the
    journal is."""
    import brain_run_journal  # noqa: PLC0415 — beside this file
    brain_run_journal._panel_modules()
    import changes  # noqa: PLC0415
    import consequence  # noqa: PLC0415
    return consequence, changes.VERB_WORDS


def _listed(words: list[str], more: str = "more", limit: int = 3) -> str:
    shown = words[:limit]
    if len(words) > limit:
        shown.append(f"{len(words) - limit} {more}")
    return " and ".join([", ".join(shown[:-1]), shown[-1]] if shown[1:] else shown)


def _named(acts: list[tuple], how: str) -> str:
    """The acts there are words for that came back so (`Steps._acts`)."""
    by_verb: dict[str, list] = {}
    for came, words, things in acts:
        for thing in things if came == how and words else []:
            listed = by_verb.setdefault(words[how != "ok"], [])
            if thing not in listed:
                listed.append(thing)
    return _listed([f"{verb} {_listed(things)}" for verb, things
                    in by_verb.items()], "more things")


class Steps:
    """The tool calls of one turn, and how each came back."""

    def __init__(self) -> None:
        # id: {name, input, how}; `how` is "ok", "failed", or "" until the
        # result is seen.
        self.calls: dict[str, dict] = {}
        # The last thing the model said, and whether nothing came after it.
        # Where something did, a closing line is one the CLI wrote.
        self.said = ""
        self.spoke = False
        # It closed without an error and without closing words: "silent", or
        # "line" where the CLI wrote one in their place.
        self.quiet = ""
        # The last run printed nothing of its stream: there is nothing to go by.
        self.unread = False

    # -- reading the stream --------------------------------------------------

    def see(self, event: dict) -> str:
        """One event of the stream. Returns what the model says in it."""
        words = ""
        begun = event.get("event")
        if isinstance(begun, dict):
            blocks = [begun.get("content_block")] \
                if begun.get("type") == "content_block_start" else []
        else:
            message = event.get("message")
            message = message if isinstance(message, dict) else {}
            blocks = message.get("content")
            blocks = blocks if isinstance(blocks, list) else []
            if event.get("type") == "assistant" and not event.get("parent_tool_use_id"):
                if event.get("error") or message.get("model") == BY_THE_CLI:
                    self.spoke = False
                else:
                    words = "".join(b["text"] for b in blocks if isinstance(b, dict)
                                    and b.get("type") == "text"
                                    and isinstance(b.get("text"), str))
                if words.strip():
                    self.said, self.spoke = words, True
        for block in blocks:
            kind = block.get("type") if isinstance(block, dict) else ""
            if kind in ("tool_use", "tool_result"):
                self.spoke = False
            if kind == "tool_use":
                self.calls[str(block.get("id"))] = {
                    "name": str(block.get("name") or ""), "input": block.get("input"),
                    "how": ""}
            elif kind == "tool_result":
                call = self.calls.setdefault(str(block.get("tool_use_id")),
                                             {"name": "", "input": None})
                call["how"] = "failed" if block.get("is_error") else "ok"
        return words

    def closed(self, result: dict) -> tuple[str, str]:
        """`(how, words)` for the stream's `result`: "answer", "error" (the
        words are the CLI's reason), or "quiet", a turn that closed with no
        reply in it, or with a line the CLI wrote where one should be
        (`unsaid`)."""
        words = result.get("result")
        words = words.strip() if isinstance(words, str) else ""
        subtype = str(result.get("subtype") or "")
        if result.get("is_error") or subtype.startswith("error"):
            return "error", (words or "; ".join(map(str, result.get("errors") or []))
                             or ("Reached maximum number of turns"
                                 if subtype == "error_max_turns" else ""))
        if self.spoke:
            return "answer", words or self.said.strip()
        self.quiet = "line" if words else "silent"
        return "quiet", ""

    def read(self, printed: str) -> tuple[str, bool]:
        """`(words, failed)` off everything one run printed: its answer, ""
        for none, or the CLI's reason when it closed the run as an error."""
        result, other, seen = None, [], False
        self.spoke, self.quiet = False, ""
        for line in printed.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                event = None
            if not isinstance(event, dict) or "type" not in event:
                other.append(line)
                continue
            seen = True
            self.see(event)
            if event["type"] == "result":
                result = event
        self.unread = not seen
        if result is None:
            return "" if seen else "\n".join(other).strip(), False
        how, words = self.closed(result)
        if how == "error" and result.get("num_turns") == 0 and not result.get("result"):
            # It never began (the session it was to go on with is gone), which
            # the plain output says on stderr: no reply, and no refusal.
            print(words, file=sys.stderr)
            return "", False
        return words, how == "error"

    # -- saying it -------------------------------------------------------------

    def _acts(self, consequence, verbs: dict) -> list[tuple[str, tuple | None, list]]:
        """`(how, (done, to do), things)` for each call that is not a read:
        no words where there are none for it, None where nobody can tell
        what it did. One that was tried again and went through is there once;
        the same thing asked with another value is not the same call."""
        acts = []
        for call in self.calls.values():
            name, how, given = call["name"], call.get("how") or "", call.get("input")
            asked = None
            kind, short = consequence.tool_kind(name)
            if name in READS or (kind == "mcp" and short not in consequence.GATED_MCP
                                 and short not in ALSO_DONE):
                continue
            if name in EDITS:
                path = given.get("file_path") or given.get("notebook_path") \
                    if isinstance(given, dict) else ""
                things = [os.path.basename(str(path))] if path else []
                words = ("edited", "edit")
            elif kind != "mcp":
                acts.append((how, None, [name], None))
                continue
            else:
                made = asked = consequence.calls_for(short, given)[0]
                domain, service = made["domain"], made["service"]
                told = TOOL_WORDS["send_notification"] if domain in MESSAGES \
                    else TOOL_WORDS.get(short)
                if told:
                    words, things = told[:2], [told[2]]
                else:
                    words = ("ran", "run") if domain == "script" else \
                        verbs.get(service) or MORE_WORDS.get(service) or ()
                    things = [eid.split(".", 1)[-1].replace("_", " ") for eid in
                              consequence.payload_entities(made["data"])[0] if "." in eid]
                    if any(SERIAL_RE.search(thing) for thing in things):
                        things = []
            acts.append((how, tuple(w.lower() for w in words) if things else (),
                         things, asked))
        went = [act[1:] for act in acts if act[0] == "ok" and act[1]]
        return [act[:3] for act in acts if act[0] == "ok" or act[1:] not in went]

    def changed(self) -> list[tuple] | None:
        """Its calls that may have changed something (`_acts`): none for a
        turn that only looked things up, None where nobody can tell."""
        try:
            return self._acts(*_tables()) if self.calls else []
        except Exception:  # noqa: BLE001 — not known to have changed nothing
            return None

    def unsaid(self, person: bool) -> tuple[str, str, str] | None:
        """What a turn that closed `quiet` is answered with: `(more, error,
        recorded)`, where `more` goes after what the model said (`said`).
        None where it did not close so, or neither did nor said anything.

        It goes by what came back. **Every change without an error** is a
        request that was done: the model's words are the answer, or what was
        done is, and nothing in it sounds like a failure. **Only looked
        things up**: the words before that may be the answer or only "let me
        look", so a sentence that is true of both follows them. Anything else
        (an error, a step that had not come back, a command, a line the CLI
        wrote) is told as a failure. `person` is false for a caller that uses
        the text: it gets the words alone, or `DONE` for a turn without any
        whose every change came back without an error.

        What is recorded is another thing: `empty`, unless the request was
        done and was answered in words."""
        said, acts = bool(self.said.strip()), self.changed()
        if not self.quiet or not (said or self.calls):
            return None
        clean = bool(acts) and all(how == "ok" for how, *_rest in acts)
        silent = self.quiet == "silent"
        if clean and silent and all(words is not None for _how, words, _things in acts):
            if said:
                return "", "", ""
            if person:
                named = all(words for _how, words, _things in acts)
                return f"I {_named(acts, 'ok')}." if named else DONE, "", "empty"
        if not person:
            return ("", "", "empty") if said else (DONE, "", "empty") if clean \
                else ("", "empty", "empty")
        before = "\n\n" if said else ""
        if said and silent and self.calls and acts == []:
            return before + LOOKED, "", "empty"
        return f"{before}{NO_REPLY} {self.told()}", "empty", "empty"

    def told(self) -> str:
        """What was done and what was not, to be spoken. Never raises."""
        try:
            return UNKNOWN if self.unread else self._told(*_tables())
        except Exception:  # noqa: BLE001 — the turn still has to be answered
            return UNKNOWN

    def _told(self, consequence, verbs: dict) -> str:
        acts = self._acts(consequence, verbs)
        if not acts:
            return "I had only looked things up and changed nothing." \
                if self.calls else "I had changed nothing."

        said: list[str] = []
        for how, name_it, count_it in (
                ("ok", "I {}.", "{} went through without an error."),
                ("failed", "I got an error when I tried to {}.",
                 "{} gave an error."),
                ("", "I had started to {}, and did not see it finish.",
                 "{} had not finished.")):
            if things := _named(acts, how):
                said.append(name_it.format(things))
            n = sum(came == how and words == () for came, words, _things in acts)
            if n:
                other = " other" if said else ""
                said.append(count_it.format(
                    f"One{other} step" if n == 1 else f"{n}{other} steps"))
        blind = {things[0] for _how, words, things in acts if words is None}
        if blind:
            said.append(f"I {'ran commands' if blind == {'Bash'} else 'used other tools'}, "
                        "and cannot tell what they changed.")
        certain = all(how == "ok" and words for how, words, _things in acts)
        return " ".join([*said, "Nothing else was done." if certain else CHECK])


def _cli(argv: list[str]) -> int:
    verb, kept = (argv + ["", ""])[:2]
    if len(argv) != {"read": 3, "told": 2, "unsaid": 3, "unchanged": 2}.get(verb):
        print("usage: brain_voice_steps.py read PRINTED STEPS | told STEPS | "
              "unsaid STEPS PERSON | unchanged STEPS", file=sys.stderr)
        return 2
    kept = argv[2] if verb == "read" else kept
    steps, known = Steps(), True
    try:
        with open(kept, encoding="utf-8") as fh:
            vars(steps).update(json.load(fh))
    except (OSError, ValueError, TypeError):
        known = False
    if verb == "told":
        sys.stdout.write(steps.told() if known else UNKNOWN)
        return 0
    if verb == "unchanged":
        return 0 if known and steps.changed() == [] else 1
    if verb == "unsaid":
        more, error, recorded = steps.unsaid(argv[2] == "1") or ("", "", "")
        text = (steps.said + more).strip() if steps.quiet else ""
        sys.stdout.write(f"{error}\n{recorded}\n{text}" if text else "")
        return 0
    with open(argv[1], encoding="utf-8", errors="replace") as fh:
        words, failed = steps.read(fh.read())
    with open(argv[1], "w", encoding="utf-8") as fh:
        fh.write(words)
    with open(kept, "w", encoding="utf-8") as fh:
        json.dump(vars(steps), fh)
    return 3 if failed else 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
