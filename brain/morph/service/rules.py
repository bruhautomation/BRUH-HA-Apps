"""A household rule that changes: the lines of LEARNED.md somebody takes back.

`learning.py` keeps the list and the learning pass, which never touches a
line of the household's. A person may still change their mind, and until a
new rule could name the one it replaces, both stayed and every later Tell
was told to follow both. A line marked (you) goes in two ways only:

* **their own words say it**: a Tell a person typed, whose answer names the
  line (`lesson_replaces`), or a press that is the rule (Keep here, and
  taking that back);
* **they read it and said yes**: a question or a suggestion with the line
  whole in quotation marks, or the choice between two lines that cannot
  both be followed (`ask_about`, `answer`).

Whatever takes the place of a (you) line is marked (you) itself, or the next
learning pass could fold it. Every change is one commit whose first line
shows both, and the person is told which rule it was.
"""
from __future__ import annotations

import re
import time

import cardrepair
import gitrepo
import learning
import paths
import places
import wording

SHOWN = 90      # how much of a rule a sentence quotes
MAX_ASKED = 3   # pairs one learning pass may ask about
_PLAIN = str.maketrans("“”‘’–—", "\"\"''--")
_ENDS = " .\"'"


def _said(text) -> str:
    """A rule as compared with another: without its mark, its bullet, the
    quotes around it or its full stop. The whole line or nothing: part of one
    ("Hall cards stay small", of a line that goes on "except the clock") is
    another rule, and which goes is never guessed."""
    line = learning.split_lesson(str(text or "").translate(_PLAIN).casefold().strip(_ENDS))[0]
    return re.sub(r"^[-*+] ", "", line).strip(_ENDS)


def _quotes(read: str, r: dict) -> bool:
    """Whether what somebody read has the rule in it, whole: the line and
    nothing else between two quotation marks, with or without its mark. A
    longer sentence that has the same words in it ("Show lights", of "Show
    lights that are on") is another rule here too, quoted or not."""
    def flat(text: str) -> str:     # one quotation mark for all of them
        return " ".join(re.sub(r"[\"`]", "'", text.translate(_PLAIN).casefold()).split())
    return any(re.search(rf"(?<!\w)'{re.escape(flat(line).strip(' .'))}[ .,?!]*'(?!\w)", flat(read))
               for line in (r["text"], places.marked(r)))


def _part(row: dict) -> str:
    return row.get("about", "").casefold()


def _same(row: dict) -> tuple[str, str]:
    """What makes a line that line: one rule may stand for two rooms."""
    return _said(row["text"]), _part(row)


def _named(old: str, rows: list[dict]) -> list[dict]:
    """The lines ``old`` names: a line copied with its mark is the one about
    that part of the page, and bare words are every line that says them."""
    part = places.split_mark(old.translate(_PLAIN).casefold().strip(_ENDS))[2]
    says = [r for r in rows if _said(r["text"]) == _said(old)]
    return [r for r in says if _part(r) == part] or (says if not part or len(says) == 1 else [])


def _change(rows: list[dict], olds, new: str, source: str, may, about: str = "") -> tuple[list[dict], dict]:
    """``new`` in the place of every line ``olds`` names, or those lines
    simply gone when there is no ``new``. ``about`` is the part of the page
    it is about; when nothing says, the one it already has in the list, or
    the old lines'. Answers the rows and what came of it: ``was`` and
    ``now``; ``stands``, the (you) lines ``may(row)`` says may not go, and
    then nothing changed; ``missing``, words that are no line of the list."""
    body = learning.split_lesson(new)[0]
    olds = [" ".join(str(o).split()) for o in (olds if isinstance(olds, list) else []) if _said(o)]
    was = [r for r in rows if any(r in _named(o, rows) for o in olds)]
    had = next((r for r in rows if body and _said(r["text"]) == _said(body)
                and (not about or _part(r) == about.casefold())), None)
    theirs = {r.get("about", "") for r in was}
    about = about or (had.get("about", "") if had else theirs.pop() if len(theirs) == 1 else "")
    was = [r for r in was if r is not had]
    here = {_said(r["text"]) for r in rows} | {_said(body)}
    out = {"missing": [o for o in olds if _said(o) not in here]}
    stands = [r["text"] for r in was if r["source"] == "you" and not may(r)]
    if stands or not was:
        return rows, {**out, "stands": stands}
    at = rows.index(was[0])
    yours = any(r["source"] == "you" for r in [*was, *([had] if had else [])])
    now = places.row(body, "you" if yours else source, about) if body else None
    kept = [{**r, "source": now["source"]} if r is had else r for r in rows if r not in was]
    if now and not had:
        kept.insert(at, now)
    return kept, {**out, "was": was, "now": now, "had": bool(had), "at": at}


# ------------------------------------------------------------- in words

def _quoted(texts) -> str:
    return cardrepair.names(["“" + wording.clip(t, SHOWN).rstrip(".") + "”" for t in texts])


def _changed(change: dict) -> str:
    """What happened to the rules, in a sentence and as a commit's first line."""
    many = len(change["was"]) > 1
    lead = f"The rule{'s' if many else ''} {_quoted(r['text'] for r in change['was'])} {'are' if many else 'is'}"
    if change["now"] and not many and _said(change["now"]["text"]) == _said(change["was"][0]["text"]):
        return f"{lead} about another part of the page now"
    return f"{lead} now {_quoted([change['now']['text']])}" if change["now"] else f"{lead} gone"


def _message(change: dict) -> str:
    """Both rules in the first line, and whole below it."""
    return "\n".join([_changed(change), "", *(f"Was: {r['text']}" for r in change["was"]),
                      *([f"Now: {change['now']['text']}"] if change["now"] else [])])


# --------------------------------------------------------------- a Tell

def _left_out(commit: str) -> list[tuple[int, dict]]:
    """The household's lines a Tell's own commit took out of LEARNED.md, or
    wrote in other words, each with where it stood."""
    before = learning.read_lesson_rows(gitrepo.file_at(f"{commit}~1", paths.LEARNED.name) or "")
    have = {_same(r) for r in learning.read_lesson_rows()}
    return [(i, r) for i, r in enumerate(before) if r["source"] == "you" and _same(r) not in have]


@learning._alone
def after_tell(commit: str, lesson: str, olds, *, own: bool, read: str = "", about: str = "") -> tuple[dict, str]:
    """What a finished Tell comes to in LEARNED.md: its lesson, in the place
    of the lines it says it replaces. ``own``: the request was a person's own
    words; otherwise a (you) line goes only when ``read`` quotes it whole,
    what they had in front of them when they said yes. A lesson that would
    need a line the household has not given up is not written either.

    A Tell can write the file itself, so a (you) line its commit left out
    without naming it is put back where it was. Answers the change, for
    `put_back` ({} when no rule went), and what to tell the person."""
    rows = learning.read_lesson_rows()
    lost = _left_out(commit) if commit else []
    for i, r in lost:
        rows.insert(i, r)
    rows, change = _change(rows, olds, lesson, "tell",
                           lambda r: own or _quotes(read, r), about)
    here, stands, said = {_said(r["text"]) for r in rows}, change.get("stands") or [], []
    back = [r["text"] for _, r in lost if _said(r["text"]) in here and r["text"] not in stands]
    if change.get("was"):
        learning.write_lessons(rows, message=_message(change), who="brain")
        said.append(f"{_changed(change)}. The change is in brAIn's ⚙ › Dashboard › History.")
    elif lost:
        learning.write_lessons(rows, who="morph",
                               message=f"Put back {_quoted(r['text'] for _, r in lost)}: a change had left it out")
    if back:
        said.append(f"The household's own rule{'s' if len(back) > 1 else ''} {_quoted(back)} had been left out "
                    f"of the list, and {'are' if len(back) > 1 else 'is'} back in it.")
    if stands:
        many = len(stands) > 1
        said.append(f"The household's own rule{'s' if many else ''} {_quoted(stands)} still "
                    f"stand{'' if many else 's'}: say here in your own words if {'they' if many else 'it'} should change.")
    elif lesson and not change.get("was"):
        learning.add_lesson(lesson, "tell", about=about)
    if change["missing"]:
        said.append(f"No rule in the list says {_quoted(change['missing'])}, so none was taken out for it.")
    return (change if change.get("was") else {}), " ".join(said)


@learning._alone
def put_back(change: dict) -> None:
    """Undo of a Tell that changed a rule: the old lines again. When the new
    one has been changed since, what stands now is newer and is left alone."""
    rows = learning.read_lesson_rows()
    here = [_same(r) for r in rows]
    was = [r for r in change["was"] if _same(r) not in here]
    now, at = change["now"], min(change["at"], len(rows))
    if now and not change["had"]:
        if _same(now) not in here:
            return
        at = here.index(_same(now))
        del rows[at]
    rows[at:at] = was
    learning.write_lessons(rows, who="person", message="Put back the rule"
                           f"{'s' if len(change['was']) > 1 else ''} {_quoted(r['text'] for r in change['was'])}")


@learning._alone
def pressed(text: str, olds) -> None:
    """A press that is a rule in itself (a card kept at the top, or no
    longer): the line it writes, and the one it takes back."""
    body, source, about = places.split_mark(text)
    rows, change = _change(learning.read_lesson_rows(), olds, body, source, lambda r: True, about)
    if change.get("was"):
        learning.write_lessons(rows, message=_message(change), who="person")
    elif body:
        learning.add_lesson(body, source, about=about)


# ------------------------------------------- two lines that cannot both hold

def both_stand(item: dict) -> bool:
    """Whether the two rules a question is about are both still in the list."""
    here = {_said(r["text"]) for r in learning.read_lesson_rows()}
    return all(_said(r["text"]) in here for r in item["rules"])


@learning._alone
def ask_about(pairs, sent: list[dict]) -> int:
    """The pairs of rules a learning pass says cannot both be followed, each
    as ONE question to the household with both quoted whole. The pass names
    them by the numbers it was shown (``sent``) and changes neither: a pair
    is asked about once, whatever was answered. Returns how many are new."""
    rows, data, now = learning.read_lesson_rows(), learning._load(), time.time()
    known = {it.get("key") for it in data["items"] if it.get("status") != "retracted"} | set(data["declined"])
    taken, asked = learning._taken(data), 0
    for pair in pairs if isinstance(pairs, list) else []:
        try:
            named = {_said(sent[n - 1]["text"]) for n in (int(pair["a"]), int(pair["b"])) if n > 0}
        except (TypeError, ValueError, KeyError, IndexError):
            continue
        two = [r for r in rows if _said(r["text"]) in named]
        key = learning._key(" | ".join(sorted(named)))
        if len(named) != 2 or len(two) != 2 or key in known or asked >= MAX_ASKED:
            continue
        known.add(key)
        data["items"].append({
            "id": learning._mint_id(taken, now), "key": key, "why": "", "change": "", "kind": "dashboard",
            "title": f"Which rule holds, {_quoted([two[0]['text']])} or {_quoted([two[1]['text']])}?",
            "status": "open", "created": now, "rules": two,
            # Typed, so what it does is never read off the rules' own words,
            # and it is asked on the dashboard (`learning.layout_only`).
            "action": "change", "ground": "asked"})
        asked += 1
    if asked:
        learning._save(data)
    return asked


@learning._alone
def answer(sid: str, keep) -> dict:
    """The household chose one of the two: the other goes, and the one they
    chose is theirs from now on, whoever wrote it first."""
    data = learning._load()
    item = next((it for it in data["items"] if it.get("id") == sid and it.get("rules")
                 and it.get("status") == "open"), None)
    if not item or keep not in (0, 1):
        return {"ok": False, "error": "That question is gone."}
    stand = both_stand(item)
    item.update(status="done" if stand else "retracted", decided=time.time())
    if stand:
        pressed(places.marked({**item["rules"][keep], "source": "you"}), [places.marked(item["rules"][1 - keep])])
    learning._save(data)
    return {"ok": True} if stand else {"ok": False, "error": "One of those rules has changed since, so nothing was done."}
