"""Loop two: Morph's own problems, handed to brAIn's development loop.

Some of what goes wrong cannot be fixed by changing this house's dashboard:
a card type that throws when it draws, a layout that lets two sections
overlap, a request brAIn could not carry out because Morph has no way to
express it. Those need a change to MORPH's code, in this repository — and
brAIn already has the whole machinery for that: an opt-in loop that files
reports in the owner's private repository, aliased and redacted, one issue
per fingerprint, and a cloud routine (`.claude/skills/fix-from-house`) that
fixes them and closes them.

So Morph does not grow a second copy of any of it. It keeps a small ledger
of its own faults here and publishes it as rows in the shape brAIn's
streams use (``{where, what, detail, body, impact}``) to
``/config/.morph/devloop/outbox.json``; brAIn's ``morph`` stream reads that
file on its own schedule and does everything else — the token, the review
queue, the daily cap, the verdicts. Every row's ``where`` begins "Morph",
which is how the cloud routine knows the fix belongs under ``morph/``.

Nothing leaves this box through Morph. With ``report_code_issues`` off the
outbox is written EMPTY, so turning it off stops the next pass rather than
leaving last week's rows to be filed.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import traceback
from pathlib import Path

import paths
import settings

KEEP_S = 14 * 86400
MAX_ROWS = 40
_DIGITS = re.compile(r"\d+")


# The ledger is read, changed and written from the request, watcher and tick
# threads alike: one at a time, or the later write drops the earlier row.
_LOCK = threading.Lock()


def _file():
    return paths.DATA / "faults.json"


def _fp(where: str, what: str) -> str:
    return hashlib.sha1(_DIGITS.sub("#", f"{where}|{what}".lower()).encode()).hexdigest()[:16]


def _load() -> dict:
    data = paths.read_json(_file(), {}) or {}
    return data if isinstance(data, dict) else {}


DETAIL_MAX = 5200
# Where a person's own words are filed: Settings' "What do you want to fix
# in Morph?" (Looks, From you) and a Tell's issue they chose to send
# (`tell.answer_issue`). The Tell row was left out, so it was dressed as a
# count of something Morph noticed and Settings offered no way to take it
# back.
PERSON_WHERE = ("Morph · Looks", "Morph · From you", "Morph · Tell")


def note_fault(area: str, what: str, detail: str = "", *, source: str = "morph",
               now: float | None = None) -> None:
    now = now or time.time()
    where = f"Morph · {area}"[:80]
    what = str(what or "").strip()[:160]
    if not what:
        return
    with _LOCK:
        data = _load()
        fp = _fp(where, what)
        row = data.get(fp) or {"where": where, "what": what, "first": now, "count": 0,
                               "days": [], "source": source}
        row["count"] = int(row.get("count") or 0) + 1
        row["last"] = now
        # Room for the patch a person chose to send (tell.answer_issue); brAIn's
        # stream reads at most 6000 characters of a row's body.
        row["detail"] = str(detail or row.get("detail") or "")[:DETAIL_MAX]
        day = time.strftime("%Y-%m-%d", time.localtime(now))
        if day not in row["days"]:
            row["days"] = (row["days"] + [day])[-60:]
        data[fp] = row
        paths.write_json(_file(), data)


def note_exception(area: str, exc: BaseException, *, now: float | None = None) -> None:
    """A fault in Morph's own service, from the exception it raised.

    The request loop, the watcher and the tick each caught their
    exceptions and logged them — and nothing else happened: the ledger
    held the panel's faults (a card that threw, an overlap) and not the
    service's, so a request loop failing every poll was in the add-on log
    and nowhere the development loop could see. The row names the type,
    the message and the deepest frame in Morph's own code (digits fold in
    the fingerprint, so a line that moves is the same fault), and carries
    the traceback as its detail."""
    frames = traceback.extract_tb(exc.__traceback__) or []
    here = str(Path(__file__).resolve().parent)
    frame = next((f for f in reversed(frames) if str(f.filename).startswith(here)), None)
    frame = frame or (frames[-1] if frames else None)
    where = f"{Path(frame.filename).name}:{frame.lineno}" if frame else "?"
    what = f"{type(exc).__name__} in {where}: {exc}"
    detail = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    note_fault(area, what, detail[-DETAIL_MAX:], now=now)


REQUEST_MAX = 4000


def note_request(words: str, ui: bool = False, context: str = "", *,
                 now: float | None = None) -> dict:
    """What somebody asked to have fixed in Morph, in their own words (the
    `report` request; Morph's old Settings box was its first caller).

    A person who lives with Morph has already found the problem, so the
    words go as they are: quoted, never rewritten, under ``where`` "Morph ·
    Looks" when it is about how Morph looks (the cloud routine opens the
    pane) and "Morph · From you" otherwise. The title is the first sentence
    of what was said. It rides the same ledger and outbox as Morph's own
    faults, so it reaches brAIn's development loop by the one route there
    is — and nothing leaves this box while ``report_code_issues`` is off."""
    words = " ".join(str(words or "").split())[:REQUEST_MAX]
    if len(words) < 4:
        return {"ok": False, "error": "Say what should be fixed."}
    if not settings.load()["report_code_issues"]:
        return {"ok": False, "error": "The Development loop is off in brAIn's ⚙ › Features, so nothing "
                                      "would reach the development repository. Turn it on and press Send again."}
    first = re.split(r"(?<=[.!?])\s", words, maxsplit=1)[0]
    what = first if len(first) <= 140 else first[:139].rsplit(" ", 1)[0] + "…"
    area = "Looks" if ui else "From you"
    detail = "\n".join([
        "The owner typed this into Morph's Settings → What do you want to fix in Morph?",
        "",
        *(f"> {line}" for line in words.splitlines() or [words]),
        "",
        "It is about how Morph LOOKS: open the pane it names, on the fixture and in the house's "
        "own screens, before and after the fix." if ui else
        "Find what is behind these words in Morph's code, and fix that.",
        *(["", "Context:", context[:1000]] if context else []),
    ])
    note_fault(area, what, detail, source="person", now=now)
    return {"ok": True, "fp": _fp(f"Morph · {area}"[:80], what)}


def mine(now: float | None = None) -> list[dict]:
    """What somebody sent from Settings and is still in the ledger, newest
    first, with whether brAIn has picked the outbox up since."""
    now = now or time.time()
    ack = paths.read_json(paths.DEVLOOP_ACK, {}) or {}
    picked = float(ack.get("at") or 0)
    out = []
    for fp, r in sorted(_load().items(), key=lambda kv: -float(kv[1].get("last") or 0)):
        if r.get("source") != "person" or r.get("where") not in PERSON_WHERE:
            continue
        if now - float(r.get("last") or 0) > KEEP_S:
            continue
        out.append({"fp": fp, "what": r.get("what"), "ui": r.get("where") == "Morph · Looks",
                    "at": r.get("last"), "picked": picked > float(r.get("last") or 0)})
    return out[:20]


def withdraw(fp: str) -> dict:
    """Take back something sent from Settings before brAIn files it. Only a
    person's own report: a fault Morph noted is not theirs to drop."""
    with _LOCK:
        data = _load()
        row = data.get(str(fp or ""))
        if not row or row.get("source") != "person":
            return {"ok": False, "error": "There is nothing to take back."}
        del data[fp]
        paths.write_json(_file(), data)
    return {"ok": True}


_DEBUG = re.compile(r"^\s*\[?DEBUG\b")
_CARD_LOAD = re.compile(r"^Card code (\S+?) failed to load: (.*)$", re.S)
# What the panel sends now (util.cardFailure): the cause alone in the
# message, so five cards failing for one reason are one fault, and the
# file's name in front of the detail.
_CARD_LOAD_NOW = re.compile(r"^Card code failed to load: (.*)$", re.S)
_CARD_NAME = re.compile(r"^([\w.-]+\.m?js): ")


def house_card(row: dict) -> bool:
    """Route a failed load of THIS HOUSE's card code back to the house.

    A file in /config/morph/cards is code brAIn wrote for this house in a
    Tell, so a broken one is fixed by another Tell here, not by Morph's
    developers: filing it as a fault in Morph's code sent them a bug they
    cannot see and cannot fix. It becomes a suggestion whose Do it asks
    brAIn to fix the file. Another app's file there is not Morph's code
    either, and is only logged. Answers whether the row was such a file's."""
    if str(row.get("kind") or "") != "card" or str(row.get("card_type") or "") != "custom":
        return False
    message = str(row.get("message") or "").strip()
    m = _CARD_LOAD.match(message)
    if m:
        name, error = m.group(1), m.group(2)
    else:
        # The panel stopped putting the name in the message, and this match
        # went on expecting it, so every broken house card was filed as a
        # fault in Morph's code again.
        now_m = _CARD_LOAD_NOW.match(message)
        named = _CARD_NAME.match(str(row.get("detail") or ""))
        if not now_m or not named:
            return False
        name, error = named.group(1), now_m.group(1)
    if not (paths.CARDS_DIR / name).is_file():
        return False
    import learning  # here, not at the top: learning reaches devloop lazily too
    learning.house_card_broken(name, error, now=float(row.get("ts") or 0) or None)
    return True


def ingest_errors() -> int:
    """Fold what the panel reported (``errors.jsonl``, appended by the
    integration) into the ledger, each row once."""
    with paths.take_jsonl(paths.ERRORS) as rows:
        _ingest(rows)
        return len(rows)


def _ingest(rows: list[dict]) -> None:
    for r in rows:
        kind = str(r.get("kind") or "panel")
        if kind == "loaded":
            # A card file with a "Fix the card code" suggestion open loaded
            # cleanly: news for the suggestion, never a fault.
            import learning
            learning.house_card_loaded(str(r.get("message") or ""), now=float(r.get("ts") or 0) or None)
            continue
        if kind == "cards":
            # A house card measured at phone width (util.cardFaults): the
            # house's to fix, offered as a suggestion on its file, never a
            # fault in Morph's code.
            try:
                d = json.loads(str(r.get("detail") or ""))
            except ValueError:
                continue
            if isinstance(d, dict):
                import learning
                learning.house_card_faults(str(d.get("file") or ""), str(d.get("tag") or ""), d.get("faults"),
                                           now=float(r.get("ts") or 0) or None)
            continue
        if house_card(r):
            continue

        area = {"card": "Cards", "layout": "Layout", "panel": "Panel",
                "history": "History"}.get(kind, "Panel")
        what = str(r.get("message") or "").strip()
        if _DEBUG.match(what):
            # A trace somebody left in while chasing a bug is not a fault:
            # filed, it was four issues of "DEBUG loaded <time>" a week.
            continue
        if kind == "card" and r.get("card_type"):
            what = f"A {r['card_type']} card failed to draw: {what}"
        note_fault(area, what, str(r.get("detail") or ""), now=float(r.get("ts") or time.time()))


# Where the developer who picks the issue up starts. It named
# `morph/AGENTS.md`, which does not exist in the repository: the AGENTS.md
# Morph ships is the guide brAIn reads on a house, under `defaults/`.
FIX_WHERE = ("Fix it in brAIn's Morph half: the service in `brain/morph/service/`, the "
             "panel in `brain/custom_components/brain/morph/`. How Morph is built: "
             "docs/notes/morph.md and docs/design/morph-ui.md; what "
             "brAIn is told on a house: brain/morph/defaults/AGENTS.md. Check a change "
             "with tests/manual/measure-morph.mjs (the fake house is "
             "tests/manual/morph-fixture.mjs).")


def rows(now: float | None = None) -> list[dict]:
    now = now or time.time()
    out = []
    for fp, r in sorted(_load().items(), key=lambda kv: -float(kv[1].get("last") or 0)):
        if now - float(r.get("last") or 0) > KEEP_S or (
                r.get("source") != "person" and _DEBUG.match(str(r.get("what") or ""))):
            continue
        detail = (r.get("detail") or "(none)")[:DETAIL_MAX]
        if r.get("source") == "person" and r.get("where") in PERSON_WHERE:
            # Somebody's own words: quoted as they are, not dressed as a
            # count of something Morph noticed.
            row = {"where": r["where"], "what": r["what"], "detail": detail[:400],
                   "last": float(r.get("last") or 0),
                   "body": detail + "\n\n" + FIX_WHERE,
                   "impact": {"count": r["count"], "days": len(r.get("days") or [])}}
            if r["where"] == "Morph · Looks":
                # brAIn's look stream marks a report about how something
                # looks with `ux`, which is what files it as devloop:ux and
                # sends the cloud routine to the pane; a ticked box here is
                # the same claim and has to travel the same way.
                row["ux"] = True
            out.append(row)
            if len(out) >= MAX_ROWS:
                break
            continue
        # A detail that carries its own fenced patch is markdown already; a
        # second fence around it would print the patch as text.
        fenced = ["```", detail, "```"] if "```" not in detail else [detail]
        body = "\n".join([
            f"Morph reported this {r['count']} time{'s' if r['count'] != 1 else ''} "
            f"over {len(r.get('days') or [])} day(s).",
            "",
            "Detail:",
            "",
            *fenced,
            "",
            FIX_WHERE,
        ])
        out.append({"where": r["where"], "what": r["what"], "detail": r.get("detail", "")[:400],
                    # `count` is the key brAIn's queue reads (`upstream.IMPACT_KEYS`);
                    # `times` was dropped there, and the issue counted passes.
                    "last": float(r.get("last") or 0), "body": body,
                    "impact": {"count": r["count"], "days": len(r.get("days") or [])}})
        if len(out) >= MAX_ROWS:
            break
    return out


def publish(version: str = "", now: float | None = None) -> dict:
    on = settings.load()["report_code_issues"]
    payload = {"version": version, "at": time.time(), "enabled": on,
               "rows": rows(now) if on else []}
    paths.write_json_if_changed(paths.DEVLOOP_OUTBOX, payload)
    return payload


def status() -> dict:
    ack = paths.read_json(paths.DEVLOOP_ACK, {}) or {}
    outbox = paths.read_json(paths.DEVLOOP_OUTBOX, {}) or {}
    return {"enabled": settings.load()["report_code_issues"],
            "waiting": len(outbox.get("rows") or []),
            "mine": mine(),
            "filed": ack.get("filed"),
            "brain_loop_on": ack.get("loop_on")}
