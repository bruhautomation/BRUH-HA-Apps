"""brAIn's own upkeep, done by brAIn: a stale line in its instructions.

A finding told the owner to "edit line 27 of chat_identity.md" and call a
tool to record it — brAIn's housekeeping, asked of the household in words
only its developer reads. A model-written row whose words point at a line
of one of brAIn's instruction overrides (⚙ › Instructions, `instructions.
CATALOG`) that brAIn can find — by its number, or by a quoted piece of it —
is filed as ONE yes/no question instead: "brAIn's instructions for <what>
still say “…”. Shall brAIn take that line out?" Yes takes it out
(`correct`, through `instructions.drop_line`, so the override is saved and
put in force the way ⚙ saves it); No leaves it. A line brAIn cannot find
is not a question: the row stays a finding, its developer words scrubbed
(`house_words.self_said`).

A voice the household settles is the other half (#769): the instruction
overrides and the persona are words a person wrote, so a line in them that
still names the voice it replaced is not rewritten unattended. In the step
that stores the voice, brAIn files one question per file quoting the line
(`voice_questions`), and Yes replaces the old name with the new one
(`correct`); a model's row about the conflict is read as that question
too (`as_question`). The growth note that settles a voice can come from a
conversation, which is why it is a press and not a write.

A file of brAIn's own that was damaged is the third (`damaged_files`,
`damaged_row`): the store that met it kept it whole beside a new one
(`atomic_write.write_store`), and brAIn says once what was lost.

A change the house made to brAIn's page to stand in for a fix is the last:
once this brAIn has the fix, one suggestion to take it out (`stand_in_row`).

Rows of this source are written by code, so `findings_store` leaves their
words alone (`PLAIN_EXEMPT`): the quoted line is the instruction's own.
"""
from __future__ import annotations

import re
from pathlib import Path

import atomic_write
import instructions
import personality
import textclip

SOURCE = "self_care"
SOURCE_TITLE = "brAIn's own upkeep"
QUOTE_MAX = 160

_LINE_NO = re.compile(r"\bline\s+(\d{1,4})\b", re.I)
_QUOTED = re.compile(r"[“\"']([^”\"']{6,200})[”\"']")


def _keys_named(text: str) -> list[str]:
    out = []
    for key in instructions.CATALOG:
        if re.search(r"(?<![\w])" + re.escape(key) + r"(?:\.md)?(?![\w])",
                     text):
            out.append(key)
    return out


def stale_line(obj: dict) -> tuple[str, str] | None:
    """`(key, line)`: the instruction line a row's words point at and brAIn
    can read, or None."""
    if not isinstance(obj, dict):
        return None
    words = " ".join(str(obj.get(k) or "") for k in
                     ("text", "claim", "detail", "fix"))
    for key in _keys_named(words):
        lines = instructions.override_lines(key)
        if not lines:
            continue
        for m in _LINE_NO.finditer(words):
            n = int(m.group(1))
            if 1 <= n <= len(lines) and lines[n - 1].strip():
                return key, lines[n - 1].strip()
        for m in _QUOTED.finditer(words):
            piece = m.group(1).strip().lower()
            for line in lines:
                if piece and piece in line.lower():
                    return key, line.strip()
    return None


# The persona, beside the instruction overrides: the other file of brAIn's
# own that says who it is.
PERSONA_KEY = "personality"
PERSONA_WHAT = "who brAIn is (⚙ › Personality)"
def _what(key: str) -> str:
    return PERSONA_WHAT if key == PERSONA_KEY else instructions.CATALOG[key][0]


def _replaced(voice: str, old: str = "") -> list[str]:
    """The voices brAIn no longer speaks with: the one just replaced and
    every one the store remembers replacing. Only these are ever read as a
    voice in a line — a capitalised word beside "voice" ("the Assistant
    voice pipeline", "Voice: Dutch accent") is the household's words."""
    known = ([old] if old else []) + list(personality.load().get("replaced")
                                          or [])
    return [k for k in dict.fromkeys(str(k).strip() for k in known)
            if k and k.lower() != voice.lower()]


def _voices_named(line: str, known) -> list[str]:
    """The replaced voices a line about a voice names."""
    if not re.search(r"\bvoice\b", line, re.I):
        return []
    return [k for k in known if re.search(
        r"(?<![\w])" + re.escape(k) + r"(?![\w])", line, re.I)]


def voice_conflicts(voice: str, old: str = "") -> list[tuple[str, str, str]]:
    """``(key, line, new)``: every line of brAIn's instruction overrides and
    its persona that names a voice other than ``voice``, with that name
    replaced by ``voice``. [] when no voice is stored."""
    voice = str(voice or "").strip()
    known = _replaced(voice, old) if voice else []
    if not known:
        return []
    files = [(key, instructions.override_lines(key))
             for key in instructions.CATALOG]
    files.append((PERSONA_KEY, str(personality.load().get("persona")
                                   or "").split("\n")))
    out = []
    for key, lines in files:
        for line in lines:
            names = _voices_named(line, known)
            if not names:
                continue
            new = line
            for name in names:
                new = re.sub(r"(?<![\w])" + re.escape(name) + r"(?![\w])",
                             voice, new, flags=re.I)
            out.append((key, line.strip(), new.strip()))
    return out


def _voice_question(voice: str, conflicts) -> dict:
    keys = list(dict.fromkeys(k for k, _l, _n in conflicts))
    what = " and ".join(f"“{_what(k)}”" for k in keys)
    # Every line the Yes changes is quoted: a press is agreement to what
    # it can see.
    quoted = "” and “".join(textclip.clip(line, QUOTE_MAX)
                           for _k, line, _n in conflicts)
    claim = (f"brAIn's voice is now {voice}, but its instructions for {what} "
             f"still say “{quoted}”. Shall brAIn change "
             f"{'that line' if len(conflicts) == 1 else 'those lines'} "
             f"to say {voice}?")
    return {
        "text": f"Change brAIn's {what} instructions to say the {voice} "
                "voice?",
        "claim": claim,
        "detail": "",
        "fix": "",
        "kind": "question",
        "severity": "info",
        "fixable": False,
        "source": SOURCE,
        "source_title": SOURCE_TITLE,
        "entity_id": "",
        "self_edit": {"edits": [{"key": k, "line": line, "new": new}
                                for k, line, new in conflicts]},
    }


def voice_questions(voice: str, old: str = "") -> list[dict]:
    """One question per file that still names a voice other than the one
    just settled, each a one-press edit."""
    by_key: dict[str, list] = {}
    for found in voice_conflicts(voice, old):
        by_key.setdefault(found[0], []).append(found)
    return [_voice_question(voice, found) for found in by_key.values()]


def choice_question(chosen: str, stored: str = "") -> dict:
    """The household's voice choice, found in memory while the stored voice
    is another (1534): ONE question whose Yes stores ``chosen`` — which the
    chat and the terminal read over any instruction line naming another
    voice (`personality.prompt_block`) — and changes every line of brAIn's
    instruction overrides and persona that names ``stored`` (quoted, as
    `voice_questions` quotes them). Never a write without the press: those
    files are words a person wrote."""
    conflicts = voice_conflicts(chosen, stored) if stored else []
    was = (f"brAIn still speaks with {stored}" if stored else
           "brAIn has no voice stored")
    claim = (f"brAIn's memory says the household chose {chosen} as brAIn's "
             f"voice, but {was}. Shall brAIn speak with {chosen} from now "
             "on?")
    # Every line the Yes changes is quoted, in the detail the card shows
    # under the question: a press is agreement to what it can see.
    detail = ""
    if conflicts:
        keys = list(dict.fromkeys(k for k, _l, _n in conflicts))
        what = " and ".join(f"“{_what(k)}”" for k in keys)
        quoted = "” and “".join(textclip.clip(line, QUOTE_MAX)
                               for _k, line, _n in conflicts)
        detail = (f"Yes also changes its instructions for {what}, which "
                  f"say “{quoted}”, to say {chosen}.")
    return {
        "text": f"Make {chosen} brAIn's spoken voice?",
        "claim": claim,
        "detail": detail,
        "fix": "",
        "kind": "question",
        "severity": "info",
        "fixable": False,
        "source": SOURCE,
        "source_title": SOURCE_TITLE,
        "entity_id": "",
        "self_edit": {"voice": chosen,
                      "edits": [{"key": k, "line": line, "new": new}
                                for k, line, new in conflicts]},
    }


def as_question(obj: dict) -> dict | None:
    """The fields that make a row the question brAIn asks itself, or None
    when the row points at no line brAIn can find. A row about brAIn's
    voice while a file still names another one is the voice question."""
    if not isinstance(obj, dict) or obj.get("self_edit"):
        return None
    found = stale_line(obj)
    if found is None:
        words = " ".join(str(obj.get(k) or "") for k in
                         ("text", "claim", "detail", "fix"))
        voice = personality.identity().get("voice") or ""
        if voice and re.search(r"\bvoice\b", words, re.I):
            conflicts = voice_conflicts(voice)
            if conflicts:
                return _voice_question(voice, conflicts)
        return None
    key, line = found
    what = instructions.CATALOG[key][0]
    quoted = textclip.clip(line, QUOTE_MAX)
    claim = (f"brAIn's instructions for “{what}” still say “{quoted}”, "
             "which is out of date. Shall brAIn take that line out?")
    return {
        "text": f"Take an out-of-date line out of brAIn's “{what}” instructions?",
        "claim": claim,
        "detail": "",
        "fix": "",
        "kind": "question",
        "severity": "info",
        "fixable": False,
        "source": SOURCE,
        "source_title": SOURCE_TITLE,
        "entity_id": "",
        "self_edit": {"key": key, "line": line},
    }


def correct(row: dict) -> bool:
    """Yes: take the line out, or make the edits the question named.
    Whether anything was there to change."""
    edit = (row or {}).get("self_edit") or {}
    edits = edit.get("edits") if isinstance(edit.get("edits"), list) else [
        {"key": edit.get("key"), "line": edit.get("line"), "new": None}]
    # A voice choice (`choice_question`): stored first, so the lines are
    # changed to the voice that is now the stored answer.
    voiced = bool(edit.get("voice")) and personality.set_voice(
        str(edit["voice"]))
    by_key: dict[str, list] = {}
    for e in edits:
        if not isinstance(e, dict) or not str(e.get("line") or ""):
            continue
        key = str(e.get("key") or "")
        if key != PERSONA_KEY and key not in instructions.CATALOG:
            continue
        new = e.get("new")
        by_key.setdefault(key, []).append(
            (str(e["line"]), None if new is None else str(new)))
    done = False
    for key, pairs in by_key.items():
        if key == PERSONA_KEY:
            done = personality.edit_persona_lines(
                [(line, new) for line, new in pairs if new is not None]) or done
        else:
            done = instructions.edit_lines(key, pairs) or done
    return done or voiced


# ---------------------------------------------------------------------------
# What the household chose against what brAIn's own files say (#1679)
# ---------------------------------------------------------------------------
#
# Three stored choices, each read off its own store: the voice and the name
# (`personality`, with the ones they replaced) and the house rules
# (`house_rules`, compiled). Each is compared with brAIn's instruction
# overrides and its persona, line by line. A line naming a replaced voice
# or name is a typed edit (the old word for the new one) the owner applies
# with Yes; a line naming an entity a house rule caps, with a figure past
# the cap, has no typed edit and is named, file and line, for the owner to
# change on the instructions screen. brAIn never rewrites its own files on
# its own: ONE finding either way.

# A figure on its own: never part of a word, a clock time ("22:30") or a
# date.
_NUMBER = re.compile(r"(?<![\w.:/-])(\d{1,3}(?:\.\d+)?)(?![\w.:/])")


def _files() -> list[tuple[str, list[str]]]:
    out = [(key, instructions.override_lines(key))
           for key in instructions.CATALOG]
    out.append((PERSONA_KEY, str(personality.load().get("persona")
                                 or "").split("\n")))
    return [(k, lines) for k, lines in out if lines]


def _named(word: str, line: str) -> bool:
    return bool(re.search(r"(?<![\w])" + re.escape(word) + r"(?![\w])",
                          line, re.I))


def disagreements(rules: list[dict] | None = None) -> list[dict]:
    """Every line of brAIn's own files that disagrees with a stored choice:
    ``{"key", "line_no", "line", "why", "new"}`` (``new`` None when there
    is no typed edit). [] while Personality is off for the name and voice
    halves (nothing reads them then)."""
    out: list[dict] = []
    who = personality.identity()
    data = personality.load() if personality.enabled() else {}
    name = str(who.get("name") or "")
    voice = str(who.get("voice") or "")
    old_names = [n for n in data.get("replaced_names") or []
                 if n and n.lower() != name.lower()
                 and n.lower() != personality.DEFAULT_NAME.lower()]
    old_voices = _replaced(voice) if voice else []
    caps = []
    for rule in rules or ():
        c = (rule or {}).get("compiled") if isinstance(rule, dict) else None
        if isinstance(c, dict) and c.get("ceiling_key") and c.get("entities"):
            caps.append((c, str(rule.get("text") or "")))
    for key, lines in _files():
        for i, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            new = line
            why = []
            for old in old_names if name else ():
                if _named(old, new):
                    new = re.sub(r"(?<![\w])" + re.escape(old) + r"(?![\w])",
                                 name, new, flags=re.I)
                    why.append(f"it calls brAIn {old}, and its name is now "
                               f"{name}")
            for old in _voices_named(new, old_voices):
                new = re.sub(r"(?<![\w])" + re.escape(old) + r"(?![\w])",
                             voice, new, flags=re.I)
                why.append(f"it names the {old} voice, and brAIn speaks with "
                           f"{voice} now")
            if why:
                out.append({"key": key, "line_no": i, "line": line.strip(),
                            "why": "; ".join(why), "new": new.strip()})
                continue
            for c, text in caps:
                if not any(_named(e, line) for e in c["entities"]):
                    continue
                over = [float(n) for n in _NUMBER.findall(line)
                        if float(n) > float(c["ceiling"])]
                if over:
                    out.append({
                        "key": key, "line_no": i, "line": line.strip(),
                        "why": (f"it gives {over[0]:g}, past the house rule "
                                f"“{textclip.clip(text, QUOTE_MAX)}”"),
                        "new": None})
                    break
    return out


def disagreement_row(found: list[dict]) -> dict | None:
    """ONE finding for every disagreeing line: a question whose Yes makes
    the typed edits when every line has one, else a finding naming each
    file and line for the owner to change on the instructions screen."""
    if not found:
        return None
    where = "; ".join(
        f"line {f['line_no']} of “{_what(f['key'])}”: “"
        f"{textclip.clip(f['line'], QUOTE_MAX)}” ({f['why']})"
        for f in found[:6])
    base = {"detail": f"brAIn's own files disagree with what the household "
                      f"chose: {where}.",
            "severity": "info", "fixable": False, "source": SOURCE,
            "source_title": SOURCE_TITLE, "entity_id": ""}
    if all(f["new"] is not None for f in found):
        return {**base,
                "text": "Bring brAIn's own instructions in line with what "
                        "the household chose?",
                "claim": ("Yes changes "
                          + ("that line" if len(found) == 1 else
                             "those lines") + " as quoted; No leaves them."),
                "fix": "", "kind": "question",
                "self_edit": {"edits": [{"key": f["key"], "line": f["line"],
                                         "new": f["new"]} for f in found]}}
    first = next(f for f in found if f["new"] is None)
    return {**base,
            "text": "A line of brAIn's instructions disagrees with a house "
                    "choice",
            "claim": base["detail"],
            "fix": ((f"Open Settings, Personality and change line "
                     f"{first['line_no']} of the personality."
                     if first["key"] == PERSONA_KEY else
                     f"Open Settings, Instructions, “{_what(first['key'])}” "
                     f"and change line {first['line_no']}.")
                    + " The house rule is enforced either way.")}


# What each file held, in the household's words, and what a person can do
# about losing it ("" is nothing: the card only says so).
_FILES = {
    "settings.json": (
        "the settings", "Open Settings and set again what you had changed."),
    "facts.json": (
        "what it had learned about the house",
        "Tell brAIn again anything it should know; the rest it learns by "
        "itself."),
    "schedule.json": ("when it last did each regular job", ""),
    "turns.json": (
        "which days of the year it had already told you about", ""),
    "on-time.json": ("since when its regular jobs have been on", ""),
    "day_counts.json": ("its count of what it did this month", ""),
    "timed-actions.json": (
        "what it was asked to do at a set time",
        "Ask again for anything it was going to do later."),
    "notify-queue.json": ("the messages it was holding back until later", ""),
    "findings.json": ("the list under Needs you", ""),
    "findings-settled.json": (
        "your answers to earlier reports",
        "Answer again anything that comes back."),
    "todo.json": ("the To Do list", "Add again what is still to be done."),
    "notes.json": ("the notes", ""),
    "feedback.json": ("what you said about its cards", ""),
    "prompt_overrides.json": (
        "which cards you have and how you changed them",
        "Look through your cards and change again what you had changed."),
    "user_categories.json": (
        "the cards you made", "Make again the ones you miss."),
    "card_tags.json": ("the labels on your cards", ""),
    "people.json": (
        "what it knows about the people here",
        "Look through People and fill in what is missing."),
    "personality.json": (
        "its name, voice and personality",
        "Open Settings, Personality and choose them again."),
    "proposals.json": ("what it had offered to set up", ""),
    "proposals-settled.json": ("your answers to what it offered", ""),
    "intents.json": (
        "what it was waiting to do for you",
        "Ask again for anything it was waiting to do."),
}


def damaged_files(folders, since: float) -> list[tuple[float, Path]]:
    """`[(when, copy)]`: the damaged files moved out of the way in
    ``folders`` after ``since``, oldest first."""
    out = []
    for folder in dict.fromkeys(Path(f) for f in folders):
        for copy in folder.glob(f"*{atomic_write.ASIDE_MARK}*"):
            stamp = copy.name.rsplit(atomic_write.ASIDE_MARK, 1)[1]
            if stamp.isdigit() and int(stamp) / 1000 > since:
                out.append((int(stamp) / 1000, copy))
    return sorted(out)


def damaged_row(copy: Path, day: str) -> dict:
    """The finding that says a file of brAIn's own was damaged, what it held
    and where it is kept. ``day`` is in the sentence, so the same file
    damaged again another day is said again."""
    name = copy.name.rsplit(atomic_write.ASIDE_MARK, 1)[0]
    held, step = _FILES.get(name, ("some of its own records", ""))
    return {
        "text": f"On {day} brAIn lost {held}",
        "claim": f"brAIn lost {held}: its file was damaged and could not be "
                 "read, so brAIn started a new one.",
        "detail": f"The damaged file is kept as {copy}.",
        "fix": step, "todo_text": step, "severity": "warning",
        "fixable": False, "informational": not step, "source": SOURCE,
        "source_title": SOURCE_TITLE, "entity_id": ""}


def stand_in_row(rows: list[dict]) -> dict:
    """The suggestion to take out the changes to brAIn's page that stood in
    for a fix this brAIn now has. ``rows`` are ``{"n", "files", "change"}``:
    the report's number, the files its mark is in and, when it can be said
    plainly, what was fixed. Never a word of the files themselves."""
    one = len(rows) == 1
    numbers = textclip.clip(", ".join(f"#{r['n']}" for r in rows), 60)
    changes = "; ".join(str(r["change"]) for r in rows if r.get("change"))
    files = " and ".join(dict.fromkeys(f for r in rows for f in r["files"]))
    claim = (f"{'A change' if one else 'Changes'} to brAIn's page for {numbers} "
             "may not be needed any more")
    return {
        "text": claim, "claim": claim,
        "detail": (f"This house changed brAIn's page while {numbers} waited for a "
                   f"fix{f' ({textclip.clip(changes, 200)})' if changes else ''}. "
                   f"This version of brAIn has the {'fix' if one else 'fixes'}. The "
                   f"{'change is' if one else 'changes are'} marked {numbers} in "
                   f"{files}."),
        "fix": (f"Take the {'change' if one else 'changes'} out, then look at brAIn's "
                "page: brAIn cannot tell by itself whether it looks right without "
                f"{'it' if one else 'them'}."),
        "kind": "problem", "severity": "info", "stakes": "low", "fixable": True,
        "source": SOURCE, "source_title": SOURCE_TITLE, "entity_id": "",
    }


__all__ = ["PERSONA_KEY", "SOURCE", "SOURCE_TITLE", "as_question", "choice_question",
           "correct", "damaged_files", "damaged_row", "disagreement_row", "disagreements",
           "stand_in_row", "stale_line", "voice_conflicts", "voice_questions"]
