"""The owner's own verdict on a fix, asked once, after the fix has landed.

A fault verifies itself: its fingerprint stops appearing and the house
says "Held". A request somebody typed into *What do you want to fix?*
(and a thing the chat said it could not do) has no fingerprint to stop:
the cloud closes it "Fixed in brAIn x.y.z", the house installs x.y.z,
and nothing on either side ever learns whether the person who asked got
what they asked for. The `Done when:` line was the bar, and nobody held
the fix to it on the house it came from.

So, once the house runs the release the fix shipped in, ONE question
case is filed on Today — "brAIn x.y.z was meant to fix this. Is it fixed
here?" — and the answer goes back on the issue as the comment the cloud
reads: *The owner confirms this is fixed* closes the loop, *Not fixed on
brAIn x.y.z: <their words>* reopens it for the next run's drain. Three
rules. **Asked once per fix**: a report fixed again under a new release
is asked again, and never otherwise. **Only where the owner can answer**
(`VERIFY_STREAMS`): their own requests and the chat's unmet ones, never
a gap or an idea a model wrote, which reads as a quiz about somebody
else's sentence. Nothing is written to memory either way — this is a
fact about brAIn, not the house — and the press settles the question
under its own kind so the scorecard does not count it as a rule being
right or wrong. Pure over what it is handed: the server files and
records, `upstream.owner_answer` carries the answer to the queue.
"""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path

import atomic_write
from textclip import clip

from . import data_dir
from .upstream import (
    _DONE_RE, _OWNER_RE, _field, product_of, running_at_least, running_for, version_tuple)

log = logging.getLogger("brain.devloop")

SOURCE = "devloop_verify"
SOURCE_TITLE = "Development loop"
TEXT_PREFIX = "Is this fixed now: "
# How a question was worded before it was named in words: the report's
# fingerprint, then the release. A row filed that way is still found.
LEGACY_TEXT_PREFIX = "Was this fixed: "
_LEGACY_FP_RE = re.compile(r"^[0-9a-f]{8,64}$")
VERIFY_STREAMS = frozenset({"look", "unmet"})
MAX_STATE = 300
# How long an unanswered question stays on Today. Past it the question is
# a leftover nobody recognises (#605): it is withdrawn, nothing is posted.
QUESTION_TTL_DAYS = 14


def state_file() -> Path:
    return data_dir() / "verify.json"


def load() -> dict:
    try:
        data = json.loads(state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(data: dict) -> None:
    if len(data) > MAX_STATE:
        keep = sorted(data.items(), key=lambda kv: float(
            (kv[1] or {}).get("at") or 0))[-MAX_STATE:]
        data = dict(keep)
    try:
        atomic_write.write_json(state_file(), data, mode=0o600)
    except OSError as exc:
        log.info("could not write the verify ledger: %s", exc)


def live_version(addon: str, integration: dict | None) -> str:
    """The brAIn release that is actually RUNNING here (#535).

    run.sh deploys a new integration at every start and Home Assistant goes
    on running the one it loaded until it restarts, so the add-on can be on
    a release whose fixes are not live yet. The older of the two is what a
    fix is checked against; "" ("could not tell") while a restart is owed
    and nothing says what Home Assistant loaded. ``integration`` is
    `server._integration_versions()`; None (not known) leaves the add-on's.
    """
    integ = integration or {}
    loaded = str(integ.get("loaded") or "")
    have, mine = version_tuple(loaded), version_tuple(addon)
    if integ.get("restart_pending") and have is None:
        return ""
    if have is not None and mine is not None and have < mine:
        return loaded
    return str(addon or "")


def due_lines(items: dict, version: str, state: dict, live_ts: set[int],
               products: dict | None = None) -> list[tuple[dict, dict]]:
    """``(report, words)`` for every fix this house now runs that is due a
    line on *Updates to check* (#1944): one a person can try by hand
    (`tryable`), that no later report about the same thing has replaced
    (`superseded`), and that can be said in everyday words (`line_words`).
    A fix whose release is unknown is never asked about: "is x.y.z here"
    has no answer when x.y.z is. ``version`` is brAIn's RUNNING release
    (`live_version`)."""
    out = []
    for entry in _eligible(items, version, state, live_ts, products):
        if not tryable(entry) or superseded(entry, items):
            continue
        words = line_words(entry)
        if words:
            out.append((entry, words))
    return out


def tryable(entry: dict) -> bool:
    """Whether a person can try the change by hand: a thing the chat could
    not do (asked again in Ask), or a request whose fix is on a screen
    (the report's own ``ux``, which the run that wrote it set from its
    typed ``ui`` field). A fix to a prompt, a check's wording or the
    machinery behind the screen is not something anybody can press and
    see, so it is never asked about."""
    stream = str((entry or {}).get("stream") or "")
    return stream == "unmet" or (stream == "look" and entry.get("ux") is True)


def symptom_of(entry: dict) -> tuple[str, str]:
    """What a report is about, for telling a later report on the same
    thing: its add-on and its own title, folded."""
    title = _title_and_place(entry or {})[0]
    folded = re.sub(r"[^\w ]+", " ", _household_terms(title).casefold())
    return product_of(entry or {}), " ".join(folded.split())


def superseded(entry: dict, items: dict) -> bool:
    """Whether a LATER report about the same thing has replaced this one:
    filed after it, so either the thing came back (and the old fix is not
    the answer) or it was fixed again (and that fix is the one to try)."""
    key = symptom_of(entry)
    if not key[1]:
        return False
    since = float(entry.get("first_seen") or 0)
    return any(
        isinstance(other, dict) and other is not entry and not other.get("add_to")
        and other.get("fp") != entry.get("fp")
        and float(other.get("first_seen") or 0) > since
        and symptom_of(other) == key
        for other in (items or {}).values())


def _eligible(items: dict, version: str, state: dict, live_ts: set[int],
              products: dict | None = None) -> list[dict]:
    out = []
    for entry in sorted((e for e in items.values() if isinstance(e, dict)),
                        key=lambda e: float(e.get("closed_at") or 0)):
        if (entry.get("verdict") != "fixed"
                or str(entry.get("stream") or "") not in VERIFY_STREAMS
                or not entry.get("fixed_in")
                or running_at_least(running_for(entry, version, products),
                                    entry["fixed_in"]) is not True):
            continue
        rec = state.get(entry["fp"]) or {}
        if rec.get("fixed_in") == entry["fixed_in"]:
            # Asked under this release already, answered or still open.
            continue
        if int(rec.get("ts") or 0) in live_ts:
            continue
        out.append(entry)
    return out


def moot(entry: dict | None, rec: dict | None,
         now: float | None = None, items: dict | None = None) -> str:
    """Why an open question is about a fix that is no longer the fix, or
    "" while it still stands: the report has gone from the queue, was
    reopened, or was fixed again in a newer release (which is asked about
    on its own). Everything else is the person's to answer.

    It also answered Yes for brAIn ("brAIn checked on brAIn V") when a
    report whose stream clears was not seen after the install. No such
    question is ever asked — only `VERIFY_STREAMS` are, and neither
    clears, because a request with no fingerprint has nothing to stop —
    so that branch could not run, and a cleared fault is said on its own
    issue by upstream's **Held** follow-up.
    """
    rec = rec or {}
    if not isinstance(entry, dict):
        return "the report is no longer on brAIn's list"
    if entry.get("verdict") != "fixed":
        return "the report was reopened, so the fix is being looked at again"
    if items is not None and superseded(entry, items):
        return "a later report about the same thing replaced it"
    asked_for = str(rec.get("fixed_in") or "")
    fixed_in = str(entry.get("fixed_in") or "")
    if asked_for and fixed_in and asked_for != fixed_in:
        return (f"it was fixed again in {fixed_in}, and that fix is "
                "asked about on its own")
    asked_at = float(rec.get("at") or 0)
    if (now is not None and asked_at and not rec.get("answer")
            and now - asked_at > QUESTION_TTL_DAYS * 86400):
        return (f"nobody answered it in {QUESTION_TTL_DAYS} days, so brAIn "
                "stopped asking")
    return ""


# The store's cap on a row's `text` (`findings_store.MAX_TEXT`). A text over
# it is cut by the store and the rest put at the head of the detail, which
# is how a card ended "…(Fix: Findings never" over a detail starting "say
# who acts:". The question is composed to fit, so the store never cuts it.
TEXT_CHARS = 200
# A report's place as the streams write it: "Fix: <title>" (a request, a
# report the chat wrote), "Gap: …", "Idea: …", "Design: …", optionally led
# by the add-on it is about ("GardenRX · Fix: …"). Anything else is a place
# ("Chat", "Today") and the report's sentence is its title.
_KIND_TITLE_RE = re.compile(
    r"^(?:(?P<addon>[^·]{1,40}?) · )?(?:Fix|Gap|Idea|Design): (?P<title>.+)$")
# A sentence a developer wrote for a developer: code quotes, a call, a
# CONSTANT_NAME, a snake_case name (a tool, a setting, a function) or a
# file. A person checking whether the fix held reads none of it.
_DEVELOPER_RE = re.compile(
    r"`|\w\(\)|\b\w+\([^)]*\)|\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b"
    r"|\b[a-z][a-z0-9]*_[a-z0-9_]+\b|\b[\w-]+\.(?:py|js|mjs|ts|css|sh|json|yaml)\b")
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


def _title_and_place(entry: dict) -> tuple[str, str]:
    """``(title, place)``: the report's own title and, when its ``where``
    is a place rather than a title, that place."""
    where = " ".join(str(entry.get("where") or "").split())
    what = " ".join(str(entry.get("what") or "").split()).rstrip(" .")
    m = _KIND_TITLE_RE.match(where)
    if m:
        return m.group("title").strip().rstrip(" ."), ""
    return what, where


def _plain_sentences(text: str) -> str:
    """``text`` less every sentence written for a developer."""
    kept = [s for s in _SENTENCE_RE.split(" ".join(str(text or "").split()))
            if s and not _DEVELOPER_RE.search(s)]
    return " ".join(kept).strip()


# A component or internal term a report's author used and a household never
# meets on its screen (#830), with what the screen calls it. The question
# is asked in these words; a sentence still holding one is left out.
_HOUSEHOLD_TERMS = (
    (re.compile(r"\s*\b(?:in|inside|within|on|through|via)\s+(?:the\s+)?"
                r"(?:ingress\s+)?i?frame\b", re.I), ""),
    (re.compile(r"\s*\b(?:in|inside|within|on|through|via|over)\s+(?:the\s+)?"
                r"ingress(?:\s+(?:page|panel|view|proxy|url))?\b", re.I), ""),
    (re.compile(r"\b(?P<v>dies|fails|stops|times\s+out|ends)\s+(?:at|on|after|"
                r"past|against)\s+(?:the\s+)?(?:\d+\s*(?:s|sec|seconds?)\s+)?"
                r"quick[\s-]+(?:talk[\s-]+)?run\s+(?:time\s+)?(?:limit|cap|"
                r"timeout)\b", re.I), "is cut off before it finishes"),
    (re.compile(r"\b(?:die|died|fail|failed|stop|stopped|time\s+out|timed\s+"
                r"out|end|ended)\s+(?:at|on|after|past|against)\s+(?:the\s+)?"
                r"(?:\d+\s*(?:s|sec|seconds?)\s+)?quick[\s-]+(?:talk[\s-]+)?run"
                r"\s+(?:time\s+)?(?:limit|cap|timeout)\b", re.I),
     "are cut off before they finish"),
    (re.compile(r"\b(?:the\s+)?(?:\d+\s*(?:s|sec|seconds?)\s+)?quick[\s-]+"
                r"(?:talk[\s-]+)?run\s+(?:time\s+)?(?:limit|cap|timeout)\b",
                re.I), "the time limit"),
    (re.compile(r"\bquick[\s-]+(?:talk[\s-]+)?runs?\b", re.I), "short reply"),
    (re.compile(r"\b(?:the\s+)?chat\s+composer\b", re.I), "the message box in Ask"),
    (re.compile(r"\bcomposer\b", re.I), "message box"),
    (re.compile(r"\bchat\s+(?P<n>requests?|messages?|replies|reply|questions?)\b",
                re.I), None),
    (re.compile(r"\biframe\b", re.I), "page"),
    (re.compile(r"\bingress\s+", re.I), ""),
)
_INTERNAL_LEFT_RE = re.compile(
    r"\b(?:ingress|iframe|quick[\s-]+run|websocket|endpoint|subprocess|"
    r"payload|\d+\s*s\s+(?:limit|cap|timeout))\b"
    # A protocol, a wire format or a release number (#1944): what a line on
    # Updates to check may not name, because a person trying the change by
    # hand meets none of them on the screen.
    r"|\b(?:MQTT|HTTPS?|SSE|REST|JSON|YAML|API|URL|MCP|CLI|OAuth|TLS|UDP|TCP)\b"
    r"|\bv?\d+\.\d+(?:\.\d+)+\b", re.I)


def _household_terms(text: str) -> str:
    """``text`` with each internal term said as the screen says it."""
    out = str(text or "")
    for pattern, said in _HOUSEHOLD_TERMS:
        if said is None:
            out = pattern.sub(lambda m: f"{m.group('n')} in Ask", out)
        else:
            out = pattern.sub(said, out)
    out = re.sub(r"\s+([,.;:!?])", r"\1", re.sub(r"[ \t]{2,}", " ", out))
    out = out.strip()
    # "The message box…" began a title with a capital and still does.
    if str(text or "")[:1].isupper() and out[:1].islower():
        out = out[0].upper() + out[1:]
    return out


def _household_sentences(text: str) -> str:
    """``text`` in household words, less any sentence still holding an
    internal term."""
    kept = [s for s in _SENTENCE_RE.split(_household_terms(text))
            if s and not _INTERNAL_LEFT_RE.search(s)]
    return " ".join(kept).strip()


def _done_when(entry: dict) -> str:
    """The report's own bar for the fix, in plain sentences, or ""."""
    said = _plain_sentences(_field(entry, "done_when", _DONE_RE))
    said = re.sub(r"^done when:?\s*", "", said, flags=re.I)
    said = _household_sentences(said)
    return clip(said.rstrip(" ."), 240) if said else ""


def _try_step(entry: dict, place: str, product: str, what: str = "") -> str:
    """The one concrete thing to try (#605, #830, #1944), in the words of
    the screen: Ask, not "the chat", and no stream or component name.

    A thing the chat could not do is asked again in Ask; anything else is
    tried where it is, with the report's own "Done when" as what to look
    for, or else what was reported as what should no longer happen."""
    stream = str(entry.get("stream") or "")
    bar = _done_when(entry)
    if stream == "unmet":
        asked = _household_sentences(_plain_sentences(
            _field(entry, "owner_words", _OWNER_RE))).rstrip(" .")
        step = (f"In Ask, ask again: “{clip(asked, 160)}”."
                if asked else "Ask the same thing in Ask again.")
        return step + (f" You will see: {bar}." if bar else
                       " It works when brAIn does what you asked.")
    where = _household_place(place or ("" if product == "brAIn"
                                       else product))
    opening = f"Open {where} and " if where else ""
    if bar:
        one = len(_SENTENCE_RE.split(bar)) == 1
        step = (f"check that {bar[:1].lower() + bar[1:]}." if one
                else f"check this: {bar}.")
    elif what:
        step = (f"check whether this still happens: "
                f"{what[:1].lower() + what[1:]}. It works when it no "
                "longer does.")
    else:
        step = "do what you reported again. It works when it does what you asked."
    step = opening + step
    return step[:1].upper() + step[1:]


def _household_place(place: str) -> str:
    """A report's place as the screen names it: the chat is Ask."""
    return "Ask" if str(place or "").strip().casefold() == "chat" else place


def _everyday(text: str) -> str:
    """``text`` when a person reads it as it is — no code, no internal or
    protocol term, no release number — else ""."""
    text = " ".join(str(text or "").split()).strip()
    if not text or _DEVELOPER_RE.search(text) or _INTERNAL_LEFT_RE.search(text):
        return ""
    return text


# The longest a line's two halves may be: one line each on a card.
CHANGE_CHARS = 160
TRY_CHARS = 400


def line_words(entry: dict) -> dict | None:
    """``{"change", "try"}`` for one line on *Updates to check*: what the
    update changed, in everyday words, and one concrete thing to try — or
    None when the change cannot be said without a tool, protocol or
    version name, which is a change nobody tries by hand.

    The change is the report's own title in the screen's words, else its
    first plain sentence. The try step is `_try_step`, held to the same
    bar; a step that cannot be said plainly falls back to the plain "do
    what you reported again"."""
    if not isinstance(entry, dict):
        return None
    product = product_of(entry)
    title, place = _title_and_place(entry)
    place = _household_place(clip(place, 60).strip())
    what = _household_sentences(
        _plain_sentences(entry.get("what") or "")).rstrip(" .")
    change = _everyday(_household_terms(title).rstrip(" ."))
    if not change and what:
        change = _everyday(_SENTENCE_RE.split(what)[0].rstrip(" ."))
    if not change:
        return None
    if product != "brAIn":
        change = f"{product}: {change}"
    step = _everyday(_try_step(entry, place, product, what))
    if not step:
        step = _everyday(_try_step({"stream": entry.get("stream")}, place, product))
    if not step:
        return None
    return {"change": clip(change[:1].upper() + change[1:], CHANGE_CHARS),
            "try": clip(step, TRY_CHARS)}


# The one item every line sits on (#1944). The text is the store's key and
# is written by code (`SUBJECT_FOLD_EXCLUDED`), so the plain-words pass
# leaves it alone and a row is found by it.
ROW_TEXT = "Updates to check"
ROW_CLAIM = "Updates to check"


def is_row(finding: dict) -> bool:
    """Whether a live question row is the one *Updates to check* item, as
    opposed to a question filed one release at a time before it."""
    return str((finding or {}).get("text") or "").startswith(ROW_TEXT)


def row_for(lines: list[dict], now: float) -> dict:
    """The one *Updates to check* row, for `findings_store.add_case`.

    Its text carries the first change and the day it was filed, so a later
    item is a new row rather than one the settled ledger suppresses (the
    store drops a text somebody already answered). The lines themselves
    are not on the row: they are the ledger's (`lines`), so a release that
    lands while the item is up adds its lines to the same item."""
    first = str((lines[0] if lines else {}).get("change") or "")
    day = time.strftime("%d %b", time.localtime(now)).lstrip("0")
    return {
        "text": clip(f"{ROW_TEXT}: {first} ({day})", TEXT_CHARS),
        "claim": ROW_CLAIM,
        "detail": ("Recent updates changed these things you asked about. "
                   "Try each one and say whether it works now."),
        "kind": "question", "severity": "info", "stakes": "low",
        "fixable": False, "source": SOURCE, "source_title": SOURCE_TITLE,
        "entity_id": "", "evidence": [],
    }


def lines(state: dict, ts: int, items: dict | None = None) -> list[dict]:
    """The lines on the item filed as ``ts``, oldest first, each
    ``{"id", "change", "try", "answer", "by", "note"}``. A withdrawn line
    (`record_moot`) is left out. The words are the ones recorded when the
    line was asked; a line filed before they were is worded from its
    report now, and skipped when it cannot be."""
    out = []
    for fp, rec in sorted(((fp, rec) for fp, rec in (state or {}).items()
                           if isinstance(rec, dict) and rec.get("ts") == ts),
                          key=lambda kv: float(kv[1].get("at") or 0)):
        if rec.get("answer") == "moot":
            continue
        words = ({"change": rec["change"], "try": rec.get("try") or ""}
                 if rec.get("change") else line_words((items or {}).get(fp)))
        if not words:
            continue
        out.append({"id": fp, "change": words["change"], "try": words["try"],
                    "answer": str(rec.get("answer") or ""),
                    "by": str(rec.get("by") or ""),
                    "note": str(rec.get("note") or "")})
    return out


def fps_for_finding(state: dict, finding: dict) -> list[str]:
    """Every report a question row is about: a question can cover several
    (`group_row`), all recorded under the row's id. Falls back to
    `fp_for_finding` for a row filed one report at a time."""
    ts = finding.get("ts")
    out = [fp for fp, rec in state.items()
           if isinstance(rec, dict) and ts is not None and rec.get("ts") == ts]
    if out:
        return out
    fp = fp_for_finding(state, finding)
    return [fp] if fp else []


def record_asked(state: dict, fp: str, ts: int, fixed_in: str, now: float,
                 *, text: str = "", words: dict | None = None) -> dict:
    state[fp] = {"ts": int(ts), "at": int(now), "fixed_in": str(fixed_in),
                 "answer": ""}
    if text:
        state[fp]["text"] = str(text)[:400]
    if words:
        state[fp]["change"] = str(words.get("change") or "")[:CHANGE_CHARS + 2]
        state[fp]["try"] = str(words.get("try") or "")[:TRY_CHARS + 2]
    return state


def move_line(state: dict, fp: str, ts: int) -> dict:
    """A line asked on an older question row, moved onto the one item."""
    rec = state.get(fp)
    if isinstance(rec, dict):
        state[fp] = {**rec, "ts": int(ts)}
    return state


def fp_for_finding(state: dict, finding: dict) -> str:
    """The report a question row is about: by the row's id, then by its
    words, then — for a row filed the old way — the fingerprint its text
    began with."""
    ts = finding.get("ts")
    text = str(finding.get("text") or "")
    for fp, rec in state.items():
        if isinstance(rec, dict) and rec.get("ts") == ts:
            return fp
    for fp, rec in state.items():
        if isinstance(rec, dict) and text and rec.get("text") == text:
            return fp
    if text.startswith(LEGACY_TEXT_PREFIX):
        token = text[len(LEGACY_TEXT_PREFIX):].split(" ", 1)[0]
        if _LEGACY_FP_RE.match(token):
            return token
    return ""


def record_answer(state: dict, fp: str, accepted: bool, now: float, *,
                  by: str = "owner", note: str = "") -> dict:
    """One line answered: by the owner's press, or by brAIn's own check
    when the owner asked brAIn to check (#1948), with what it found."""
    rec = dict(state.get(fp) or {})
    rec["answer"] = "held" if accepted else "not_fixed"
    rec["answered_at"] = int(now)
    rec["by"] = "brain" if by == "brain" else "owner"
    rec["note"] = clip(" ".join(str(note or "").split()), 300)
    state[fp] = rec
    return state


def record_moot(state: dict, fp: str, now: float) -> dict:
    """A question withdrawn because the fix it asked about is no longer
    the fix. Nothing is posted: there is nothing to say about it."""
    rec = dict(state.get(fp) or {})
    rec["answer"] = "moot"
    rec["answered_at"] = int(now)
    state[fp] = rec
    return state


def forget_answer(state: dict, fp: str) -> dict:
    """Undo of either answer: the question is open again and the answer
    forgotten. A comment already posted stands — the next answer is
    posted beside it, which is still the truth in order."""
    rec = dict(state.get(fp) or {})
    if rec:
        rec["answer"] = ""
        for key in ("answered_at", "by", "note"):
            rec.pop(key, None)
        state[fp] = rec
    return state
