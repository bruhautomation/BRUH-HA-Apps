"""The queue from this house's fault list to a GitHub issue.

One fault, one issue, for as long as the fault exists. The rows are
`reports.faults` — the same sweep that opens every problem report and
⚙ › Diagnostics — so "what is wrong with this install" has one answer
whether a person or the loop is asking.

Four rules.

**A fingerprint is the fault, not the sentence.** `where` plus `what`
with every digit folded, so "3 of 12 runs failed" and "4 of 13 runs
failed" are one issue, and the number lives in the body where it can
move. Computed over the RAW text, never the aliased one, so a rename on
the house cannot split one fault into two issues.

**Nothing leaves without a press until review is turned off.** A new
fingerprint lands `pending`; Send moves it on, Discard ends it for good
(a discarded fingerprint is never queued again, which is the whole of
what the press means). The preview is the composed body, built by the
same function the sender calls, so what was read is what is sent.

**After the first send, the loop only ever says WHEN.** "Still happening
on 2.17.1", "not seen since Tuesday", "back again" — dates, versions and
counts, nothing from the house — so those follow-ups go without a press
even in review mode. They are what lets an issue close itself: a fix
that shipped is a fingerprint that stopped, said on the issue it fixed.

**It never raises.** It runs on the checks loop's tick, and a report
about a fault that took down the loop reporting it is the worse outcome
— `reports.file_incident`'s rule, one module over.

**The cloud's verdict comes home, and noise stops being filed.** The
routine closes every issue with a label saying what it was
(`devloop:fixed`, `declined`, `not-brain`, `duplicate`). Once an hour the
send pass reads them back with the listing call `find_issue` already
makes, and keeps the verdict beside the report (`verdicts.json`, apart
from the queue so a lost queue does not forget it). A report the cloud
called noise is never filed again by a stream that writes its own
sentences (`STAND_DOWN_STREAMS`): not under its fingerprint, and for the
Claude streams not under the part of brAIn it names either, since a run
rewords its sentence every time. A stream whose last `SLOW_WINDOW`
resolved reports were mostly noise runs half as often, says so, and can
be put back by a press. `fixed` is never noise, and a fixed fault coming
back is still *Back again*. A noise verdict also keeps what was filed and
the first line of the comment it was closed with, and the next Claude run
is shown those (`rejected`), so it learns why as well as what. Each new
report says how much it matters
(`impact`), and the most impactful are filed first under the day's cap.
"""
from __future__ import annotations

import calendar
import copy
import hashlib
import json
import logging
import re
import threading
import time

import atomic_write
import reports
from textclip import clip, said

from . import (STREAMS, WALK_APPS, data_dir, enabled, load_settings, read_token,
               stream_on)
from . import blocks, github
from .aliases import Aliases
from .plaintext import plain, without_addresses
from .siblings import PRODUCTS, spec_by_name

log = logging.getLogger("brain.devloop")

# How often the fault list is swept into the queue. Hourly: the faults
# change over hours, and the diagnostics payload is not free to build.
SWEEP_INTERVAL_S = 3600
# How long a sent fingerprint has to be absent before the issue is told it
# stopped. Two days, because a checks pass that skipped a check is not
# the fault going away and the next pass may bring it back.
CLEAR_AFTER_S = 48 * 3600
# A closed report is reopened only when its fault has gone on being seen
# for this long on a release the house installed AFTER the issue closed.
# The old rule reopened on any version change, and every update re-stamps
# every row a window still holds — a 24-hour journal, an all-time count, a
# Home Assistant restart that is owed after each install — so each update
# reopened every closed report at once, none of them new evidence.
REOPEN_AFTER_S = 24 * 3600
# How long the list is, and how many reports may wait to be sent at once.
# Only what was sent or deleted is dropped to stay under it (`_prune`); a
# written report that finds this many waiting is turned away and said so
# (`FULL_WORDS`), never kept in place of one nobody has read yet.
MAX_QUEUE = 60
FULL_WORDS = (f"{MAX_QUEUE} reports are already waiting to be sent, so brAIn "
              "could not keep this one. Send or delete some in ⚙ › Developer first.")
# What a pruned report that was filed keeps, so the next pass that sees its
# row finds its issue again (`_prune` / `_restore`), and so the cloud's
# answer to it is still read and acted on (`all_reports`): the issue, the
# verdict, the dates and flags the follow-ups decide by, and its title.
KEEP_WHEN_PRUNED = ("fp", "stream", "state", "issue", "issue_url", "sent_at",
                    "created_here", "body_digest", "verdict", "verdict_at",
                    "closed_at", "fixed_in", "first_seen", "last_seen", "seen",
                    "days", "version", "version_since", "noted_version",
                    "cleared_noted", "returned", "returned_at", "came_back_at",
                    "product", "addon", "where", "what", "ux", "owner",
                    "unlooked", "asked_at")
# The two fields *Updates to check* words its question from, kept for the
# streams it asks about (`verify.VERIFY_STREAMS`) and cut to this.
KEEP_WORDS_CHARS = 600
MAX_GONE = 400
# The streams whose issues the day's limit neither counts nor holds: brAIn
# files them about each release by itself, so a day of releases used the
# limit up and a written report waited for tomorrow.
UNCAPPED = frozenset({"screens", "canary"})
# The releases before the one a Screens issue shows whose phone pictures
# are still named (`_keep_earlier`), so a later fix has a "before".
MAX_EARLIER = 12
MAX_ABRIDGED = 20_000
FP_RE = re.compile(r"^[0-9a-f]{16}$")
# Rows that are about the fault list itself rather than a fault.
SKIP_WHERE = frozenset({"This list"})
STATES = ("pending", "ready", "sent", "discarded", "retired")

# How often the verdicts the cloud left on filed issues are read back: the
# hourly sweep's clock, with the call the marker search already makes.
VERDICT_INTERVAL_S = SWEEP_INTERVAL_S
# Issues older than the newest three pages of the listing are asked for
# one at a time, at most this many a pass: the ones still open first, then
# whichever was asked about longest ago, so every one has its turn.
VERDICT_GETS_PER_PASS = 10
# Why a report was closed as noise is the first line of its closing
# comment, read once per report: at most this many a pass, given up on
# (the label standing in) after this many failed reads, and cut to this.
REASONS_PER_PASS = 5
REASON_TRIES = 3
REASON_CHARS = 200
# The version a fix shipped in, read off the cloud's closing comment
# ("Fixed in brAIn 3.1.0 (…)", the skill's own wording). It is the one fact
# that tells "the fix is here and held" from "the fix has not arrived":
# a fault still seen on a release OLDER than the fix is not evidence
# against the fix, and a house with auto-update off used to reopen every
# fixed report a day after its next unrelated update.
FIXED_IN_RE = re.compile(
    r"\bFixed in (brAIn|" + "|".join(re.escape(p) for p in PRODUCTS)
    + r") v?(\d+\.\d+\.\d+)")
FIXED_IN_PER_PASS = 10
# How long a fixed report waits for the house to update before the wait is
# said out loud (in the scorecard body and ⚙), rather than read as silence.
UPDATE_WAIT_S = 7 * 86400
# Label → verdict, first match wins. `fixed` leads: a fix is never noise.
VERDICT_LABELS = (("devloop:fixed", "fixed"), ("devloop:duplicate", "duplicate"),
                  ("devloop:not-brain", "not_brain"), ("devloop:declined", "declined"))
VERDICTS = ("fixed", "declined", "not_brain", "duplicate", "closed")
NOISE = frozenset({"declined", "not_brain", "duplicate"})
# The streams that write their own sentences, and so stand down on a
# report the cloud called noise. A fault, a wrong or a scorecard row is
# brAIn's own measurement and keeps its follow-ups whatever the label.
# A "What do you want to fix?" report is the owner asking, and is never on
# the list: a request declined once and asked again is the owner saying it
# still matters, and a pane named in a declined report must not swallow the
# next, different request about the same pane (it did, for Settings).
STAND_DOWN_STREAMS = frozenset({"gaps", "ideas", "design", "unmet", "walkthrough"})
CLAUDE_STREAMS = frozenset({"gaps", "ideas", "design", "walkthrough", "look"})
# A stream is slowed when at least SLOW_NOISE_SHARE of its last
# SLOW_WINDOW resolved reports were noise: its interval doubles, capped at
# SLOW_MAX_HOURS (or its own interval, if that is already longer).
SLOW_WINDOW = 8
SLOW_NOISE_SHARE = 0.75
SLOW_FACTOR = 2
SLOW_MAX_HOURS = 336
MAX_RESOLVED = 400
MAX_STOOD_DOWN = 400
MAX_HELD = 400
# A fix is held when its fault stays silent this long after the house
# installed it (plan 1.3): the pass^k of the loop, measured on the house.
HELD_DAYS = 7
# How many reports the list has already dropped are told so in one pass.
HELD_PER_PASS = 10
MAX_DAYS = 60
# Screens also runs when the release this house runs has not been
# photographed yet (`due_streams`), because a weekly schedule against
# several releases a day meant most releases were never looked at. This is
# the floor between two full captures however they came due: twenty
# releases in a day are four captures, not twenty, and a capture that
# failed is tried again after this long rather than next week.
SCREENS_RELEASE_GAP_H = 6
# What a stream that could not look is filed as, by the Faults stream: one
# row per stream and reason CLASS (never the exception's own words, which
# would be a new issue per wording), and the plain sentence ⚙ › Developer
# shows under the stream. A class not listed here is refused, so a caller
# cannot mint a fingerprint.
BLIND_REASONS = {
    "screens": {
        "browser": "Chromium is not installed on this box",
        "states": "the house's calendars and addresses could not be read to blank them",
        # The same refusal because Home Assistant itself did not answer:
        # the outage the checks pass already reports once (`blind_rows`).
        "ha": "Home Assistant did not answer, so the house's calendars and "
              "addresses could not be read to blank them",
        "capture": "the capture failed before any picture was kept",
        "redaction": "no screen could be captured and redacted",
        "own-panel": "brAIn's own panel gave no picture, though other screens did",
    },
}
BLIND_WHERE = {"screens": "Screens"}
BLIND_WHAT = {"screens": "could not photograph: {reason}"}
# What a row may say about its own impact, all counts.
IMPACT_KEYS = ("count", "conversations", "days", "rows", "runs",
               "wrong", "confirmed", "endings")

_GITHUB_TOKEN_RE = re.compile(r"\b(?:github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{20,})\b")
# Held only while the files are read, changed and written, never across a
# request: a report is kept, a press is taken and an answer is recorded
# while pictures upload.
_LOCK = threading.Lock()
# One pass over the network at a time, and at most one waiting behind it.
_SENDING = threading.Lock()
_NEXT = threading.Lock()
STATE: dict = {"last_sweep": 0.0, "last_send": 0.0, "error": "", "running": False}


def _queue_file():
    return data_dir() / "queue.json"


def _load() -> dict:
    try:
        data = json.loads(_queue_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"items": {}}
    if not isinstance(data, dict) or not isinstance(data.get("items"), dict):
        return {"items": {}}
    return data


def _save(data: dict) -> None:
    atomic_write.write_json(_queue_file(), data, mode=0o600)


def all_reports(data: dict | None = None) -> dict[str, dict]:
    """Every report on the list, and every filed one the list has dropped
    (`_prune`), by fingerprint. The cloud answers an issue whenever it gets
    to it, which is often after sixty newer reports, so whatever reads that
    answer or acts on it reads this and never `items` alone."""
    data = _load() if data is None else data
    gone = data.get("gone") if isinstance(data.get("gone"), dict) else {}
    return {**{fp: e for fp, e in gone.items()
               if isinstance(e, dict) and int(e.get("issue") or 0) > 0},
            **(data.get("items") or {})}


def _put_changes(row: dict, was: dict, done: dict) -> None:
    """``row``, as the file holds it now, with what changed between ``was``
    and ``done`` put on it. What somebody else wrote meanwhile stays."""
    for key in was.keys() | done.keys():
        if key not in done:
            row.pop(key, None)
        elif key not in was or was[key] != done[key]:
            if isinstance(row.get(key), dict) and isinstance(was.get(key), dict) \
                    and isinstance(done[key], dict):
                _put_changes(row[key], was[key], done[key])
            else:
                row[key] = copy.deepcopy(done[key])


def _keep(pairs, verdicts: tuple | None = None, opened: dict | None = None) -> None:
    """Write what a send pass changed, at once: ``pairs`` of a report as it
    was read and as it is now, the same for the verdicts, and the issue the
    pass has just ``opened`` (for the day's limit). The pass holds copies
    and no lock, so this is the only way anything it learns is kept, and a
    panel stopped in the middle of a pass has lost nothing before it."""
    pairs = [(was, done) for was, done in pairs if was != done]
    if pairs or opened:
        with _LOCK:
            data = _load()
            rows = all_reports(data)
            for was, done in pairs:
                row = rows.get(done["fp"])
                if row is None:
                    if int(done.get("issue") or 0) > 0:
                        # An issue that is there is never forgotten.
                        data["items"][done["fp"]] = copy.deepcopy(done)
                    continue
                now = row.get("state")
                newer = row.get("content") != was.get("content")
                _put_changes(row, was, done)
                if newer and now in ("pending", "ready"):
                    row["state"] = now  # pictures taken while these uploaded
            if opened:
                made = data.get("created") if isinstance(data.get("created"), list) else []
                data["created"] = [r for r in made if isinstance(r, dict)
                                   and opened["at"] - float(r.get("at") or 0) < 2 * 86400
                                   ] + [opened]
            _save(data)
        for was, done in pairs:
            was.clear()
            was.update(copy.deepcopy(done))
    if verdicts and verdicts[0] != verdicts[1]:
        was, done = verdicts
        with _LOCK:
            now = _vload()
            _put_changes(now, was, done)
            _vsave(now)
        was.clear()
        was.update(copy.deepcopy(done))


def _aliased(make):
    """``make(aliases)`` with the map as it is on disk now, saved if it
    grew. Read again for every text: a report may have taught it a name
    since the pass began, and a map kept in memory would both miss that
    name and write it away again."""
    with _LOCK:
        aliases = Aliases.load()
        out = make(aliases)
        aliases.save()
    return out


def _verdict_file():
    return data_dir() / "verdicts.json"


def _vload() -> dict:
    """What the cloud said about filed reports. Kept apart from the queue:
    a reinstall that loses the queue must not forget what was declined."""
    try:
        data = json.loads(_verdict_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    for key in ("resolved", "stood_down", "filed", "slowed", "unslowed",
                "held", "refiled"):
        if not isinstance(data.get(key), dict):
            data[key] = {}
    # A stand-down was for ever until it was given 90 days (plan 0.5); one
    # recorded before then with no date starts its 90 days now, the first
    # time it is read, and is saved with that date the next time the file
    # is written.
    now = time.time()
    for row in data["stood_down"].values():
        if isinstance(row, dict):
            try:
                at = float(row.get("at") or 0)
            except (TypeError, ValueError):
                at = 0.0
            if at <= 0:
                row["at"] = now
    return data


def stand_down_s(settings: dict | None = None) -> float:
    """How long a noise verdict silences a report, in seconds: the
    devloop setting ``stand_down_days`` (90 unless the owner changed it)."""
    settings = settings if settings is not None else load_settings()
    try:
        days = int(settings.get("stand_down_days") or 90)
    except (TypeError, ValueError):
        days = 90
    return max(1, days) * 86400.0


def live_stood(stood: dict, now: float, settings: dict | None = None) -> dict:
    """The stand-downs still in force: recorded less than
    `stand_down_s` ago. An expired one silences nothing; a report that
    recurs after it is filed again, pointing at the old issue."""
    span = stand_down_s(settings)
    return {k: r for k, r in (stood or {}).items()
            if isinstance(r, dict) and now - float(r.get("at") or 0) < span}


def _vsave(data: dict) -> None:
    for key, cap in (("resolved", MAX_RESOLVED), ("stood_down", MAX_STOOD_DOWN),
                     ("held", MAX_HELD), ("refiled", MAX_STOOD_DOWN)):
        rows = data.get(key) or {}
        if len(rows) > cap:
            for k in sorted(rows, key=lambda k: float(rows[k].get("at") or 0)
                            )[:len(rows) - cap]:
                rows.pop(k, None)
    atomic_write.write_json(_verdict_file(), data, mode=0o600)


def verdict_of(issue: dict) -> str:
    """``open`` for an open issue; for a closed one the cloud's label, or
    ``closed`` when it left none."""
    if (issue or {}).get("state") != "closed":
        return "open"
    names = github.label_names(issue)
    for label, verdict in VERDICT_LABELS:
        if label in names:
            return verdict
    return "closed"


def _norm(text: str) -> str:
    text = re.sub(r"\d+", "#", str(text or "").lower())
    return " ".join(re.sub(r"[^a-z#]+", " ", text).split())


def stand_down_keys(stream: str, fp: str, where: str = "") -> set[str]:
    """The keys a report the cloud called noise is refused under: its
    fingerprint, and for a Claude stream the part of brAIn it names (its
    title, case, digits and punctuation folded) — the run rewords its
    sentence every pass, and the title is the half it keeps."""
    keys = {fp}
    if stream in CLAUDE_STREAMS and _norm(where):
        keys.add(_digest("where|" + _norm(where)))
    return keys


def effective_hours(hours: int, slowed: bool) -> int:
    """A stream's interval, doubled while it is slowed and capped."""
    hours = int(hours or 0)
    if not hours or not slowed:
        return hours
    return min(hours * SLOW_FACTOR, max(hours, SLOW_MAX_HOURS))


def _clean_impact(raw) -> dict:
    out: dict = {}
    if isinstance(raw, dict):
        if "count" not in raw and "times" in raw:
            # Morph published its count as `times` until it wrote `count`;
            # an outbox already on disk still says `times`, and dropping it
            # filed "N passes over D days" for a fault Morph had counted.
            raw = {**raw, "count": raw["times"]}
        for key in IMPACT_KEYS:
            value = raw.get(key)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                out[key] = min(value, 1_000_000)
    return out


def impact_of(entry: dict) -> dict:
    """How often, over how many days, how much it touched, and what the
    house did about it — from the row's own counts where it gave them,
    else from the passes and days this queue saw it on."""
    imp = entry.get("impact") or {}
    counted = bool(imp.get("count"))
    return {
        "often": imp.get("count") or int(entry.get("seen") or 0),
        "unit": "times" if counted else "passes",
        "conversations": imp.get("conversations", 0),
        "days": imp.get("days") or len(entry.get("days") or []),
        "rows": imp.get("rows", 0), "runs": imp.get("runs", 0),
        "wrong": imp.get("wrong", 0), "endings": imp.get("endings", 0),
        "confirmed": imp.get("confirmed", 0),
    }


def impact_score(entry: dict) -> int:
    """One deterministic number to order reports by: a day it was seen on
    is worth ten passes, a person's Wrong or confirm five."""
    i = impact_of(entry)
    return (10 * i["days"] + i["often"] + i["rows"] + i["runs"]
            + 5 * (i["wrong"] + i["confirmed"]))


def _impact_lines(entry: dict) -> list[str]:
    i = impact_of(entry)
    days = f"{i['days']} day{'s' if i['days'] != 1 else ''}"
    often = f"{i['often']} {i['unit']}"
    if i["conversations"]:
        often += f" in {i['conversations']} conversations"
    lines = ["### Impact", "", f"- **How often:** {often} over {days}"]
    affected = [f"{i[k]} {k}" for k in ("rows", "runs") if i[k]]
    if affected:
        lines.append(f"- **Affected:** {', '.join(affected)}")
    if i["wrong"] or i["confirmed"]:
        acted = []
        if i["wrong"]:
            acted.append(f"marked Wrong {i['wrong']} of "
                         f"{i['endings'] or i['wrong']} times")
        if i["confirmed"]:
            acted.append(f"confirmed {i['confirmed']} "
                         f"time{'s' if i['confirmed'] != 1 else ''}")
        lines.append(f"- **The house acted:** {', '.join(acted)}")
    return lines


def fingerprint(where: str, what: str) -> str:
    norm = re.sub(r"\d+", "#", f"{where}|{what}".strip().lower())
    return hashlib.sha256(norm.encode("utf-8", "replace")).hexdigest()[:16]


def row_key(stream: str, row: dict) -> str:
    """The fingerprint a row is kept under. One that names its own key (a
    rolling stream's one issue, an unmet capability) is that key; any other
    is the fault, digits folded."""
    return _digest(f"{stream}|{row['key']}") if row.get("key") \
        else fingerprint(str(row.get("where") or ""), str(row.get("what") or ""))


def _digest(text: str) -> str:
    """An exact hash. A rolling issue's key and body change in exactly the
    digits `fingerprint` folds away (a version, a count), so folding them
    would file every release's scorecard into the first one and never
    rewrite a body whose only change is a number."""
    return hashlib.sha256(str(text).encode("utf-8", "replace")).hexdigest()[:16]


def scrub(text: str) -> str:
    """Everything credential-shaped out: the reports' own rules plus a
    GitHub token, which this package is the first to hold — every
    control character (`plain`), so no report carries one anywhere, and
    every network address of the house (`without_addresses`)."""
    return without_addresses(
        _GITHUB_TOKEN_RE.sub("[redacted]", reports.redact(plain(text))))


def _abridged(diagnostics: dict) -> str:
    small = reports.abridge(diagnostics)
    if isinstance(small, dict):
        small.pop("faults", None)  # the issue IS one of them
    text = json.dumps(small, indent=1, ensure_ascii=False, default=str)
    return text[:MAX_ABRIDGED]


def _version(diagnostics: dict) -> str:
    v = (diagnostics or {}).get("versions") or {}
    return str(v.get("addon") or "dev") if isinstance(v, dict) else "dev"


def version_tuple(version) -> tuple[int, ...] | None:
    """``"3.1.0"`` → ``(3, 1, 0)``; None for anything that is not a release
    number (``dev``, ``?``), which compares as nothing rather than as 0."""
    m = re.match(r"^v?(\d+)\.(\d+)\.(\d+)", str(version or ""))
    return tuple(int(x) for x in m.groups()) if m else None


def running_at_least(version, fixed_in) -> bool | None:
    """Whether the house runs the release a fix shipped in. None when
    either side is not a release number — "could not tell", which no
    caller may read as either answer."""
    have, need = version_tuple(version), version_tuple(fixed_in)
    if have is None or need is None:
        return None
    return have >= need



def shipped(numbers) -> dict[int, dict]:
    """The reports among these issue numbers whose fix the running release
    of their add-on has: closed as fixed, in a release this house has
    reached. An open issue, one closed any other way, one this house did
    not file and one whose release cannot be read are left out."""
    data = _load()
    version, products = str(data.get("version") or ""), data.get("products")
    return {int(e["issue"]): e for e in all_reports(data).values()
            if int(e.get("issue") or 0) in numbers and e.get("verdict") == "fixed"
            and running_at_least(running_for(e, version, products), e.get("fixed_in"))}


def product_of(entry: dict) -> str:
    """Which BRUH add-on a report is about: brAIn unless the row said."""
    product = str((entry or {}).get("product") or "")
    return product if product in PRODUCTS else "brAIn"


def running_for(entry: dict, version: str, products: dict | None) -> str:
    """The release of the report's OWN add-on this house runs. brAIn's is
    the queue's ``version``; another add-on's is what the siblings stream
    last read off the Supervisor, or "" ("could not tell") when nothing
    has. A GardenRX fix compared against brAIn's version would be
    "installed" or "missing" by accident of two unrelated numbers."""
    product = product_of(entry)
    if product == "brAIn":
        return str(version or "")
    return str((products or {}).get(product) or "")


# ---------------------------------------------------------------------------
# Sweeping
# ---------------------------------------------------------------------------

def sweep(diagnostics: dict, names: dict | None = None,
          now: float | None = None) -> dict:
    """Fold the current fault list into the queue. Never raises.

    The faults stream's own door, kept because it is the one the hourly
    tick has always called; every stream goes through `ingest`."""
    from . import streams  # noqa: PLC0415 — streams imports reports too
    rows = streams.faults(diagnostics) if stream_on("faults") else []
    return ingest("faults", rows, diagnostics, names, now)


def ingest(stream: str, rows: list[dict], diagnostics: dict | None = None,
           names: dict | None = None, now: float | None = None, *,
           products: dict | None = None, unread=()) -> dict:
    """File one stream's rows into the queue and stamp the stream as run.

    ``products`` is the installed version of each other BRUH add-on this
    pass read; ``unread`` names the add-ons it could NOT look at, whose
    reports in this stream are marked unlooked so none is told it has not
    been seen since. Never raises."""
    try:
        with _LOCK:
            return _ingest(stream, rows or [], diagnostics or {}, names or {},
                           now or time.time(), products or {}, tuple(unread or ()))
    except Exception as exc:  # noqa: BLE001 — see the module docstring
        log.warning("devloop %s pass failed: %s", stream, exc)
        STATE["error"] = f"{stream} pass failed: {said(exc)}"[:300]
        return {"error": STATE["error"]}


def _ingest(stream: str, rows: list[dict], diagnostics: dict, names: dict,
            now: float, products: dict | None = None, unread: tuple = ()) -> dict:
    if stream not in STREAMS:
        raise ValueError(f"unknown stream: {stream}")
    settings = load_settings()
    aliases = Aliases.load()
    aliases.learn(names)
    data = _load()
    items: dict = data["items"]
    version = _version(diagnostics)
    health = (diagnostics or {}).get("health") or {}
    abridged = _abridged(diagnostics) if stream == "faults" else ""
    rolling = bool(STREAMS[stream].get("rolling"))
    seen_now: set[str] = set()
    added = stood_down = refiled = refused = 0
    waiting = sum(1 for e in items.values() if isinstance(e, dict) and _waits(e))
    verdicts = _vload() if stream in STAND_DOWN_STREAMS else None
    every_stood = verdicts["stood_down"] if verdicts else {}
    # Only a stand-down still inside its days silences (plan 0.5): a wrong
    # decline used to silence the house for good.
    stood = live_stood(every_stood, now, settings)
    for row in rows:
        where, what = str(row.get("where") or ""), str(row.get("what") or "")
        if not what:
            continue
        fp = row_key(stream, row)
        if fp in seen_now:
            continue
        seen_now.add(fp)
        # The cloud called this noise: not under its fingerprint, and not
        # under the part of brAIn it names.
        keys = stand_down_keys(stream, fp, where)
        if stood and keys & stood.keys():
            stood_down += 1
            continue
        # Read out of a log for the first time, so nothing says when it was
        # written: it may file a report nobody has filed, and is never one
        # already known seen again.
        if row.get("backlog") and (fp in items or _filed_before(data, fp)):
            continue
        # A stand-down whose days are over: the report came back after
        # them, so it is filed again as a NEW issue that names the old one.
        expired = sorted(keys & every_stood.keys())
        old = every_stood[expired[0]] if expired else None
        entry = items.get(fp)
        if entry is None and stream == "screens":
            entry = _adopt_screens(data, fp, row, version if not row.get("product")
                                   else str(row.get("product_version") or "?"), now)
        if entry is None and old is None and (not rolling or _deleted(data, fp)):
            # A report filed before whose queue entry was pruned is that
            # issue's report still: brought back with the issue and its
            # dates, so its row is read against them and never filed as a
            # new issue (the marker search reads only the newest issues).
            entry = _restore(data, fp, now)
            if entry is not None:
                items[fp] = entry
        if entry is None and not rolling and waiting >= MAX_QUEUE:
            # No room: every report on the list is waiting for somebody.
            # Turned away and said, in ⚙ › Developer and to whoever wrote
            # it; what brAIn measured itself is offered again next pass.
            refused += 1
            continue
        if old is not None:
            for key in [k for k, r in every_stood.items()
                        if k in keys or (isinstance(r, dict) and r.get("fp") == old.get("fp"))]:
                every_stood.pop(key, None)
        if entry is None:
            waiting += not rolling
            entry = items[fp] = {
                "fp": fp, "first_seen": now, "seen": 0, "stream": stream,
                # The canary is measured, and under the owner's decision
                # (plan section 0) waits for nobody's press.
                "state": "pending" if settings["review"] and stream != "canary"
                else "ready",
            }
            added += 1
        if old is not None:
            _reopen_for_refile(entry, old, settings, now)
            verdicts["refiled"][fp] = {"at": now, "issue": int(old.get("issue") or 0),
                                       "verdict": str(old.get("verdict") or ""),
                                       "stream": stream}
            refiled += 1
        # A row that says when it was last true (Morph's ledger keeps a
        # fault for a fortnight after it last happened, and republishes it
        # every pass) is seen THEN, not now: re-reading an old row is not
        # a new sighting, and treating it as one said "Still happening" on
        # every update about a trace nobody had seen in a week.
        seen_at = _seen_at(row, now)
        fresh = seen_at > float(entry.get("last_seen") or 0)
        # A report about another BRUH add-on is dated by THAT add-on's
        # release, which is what its fix will be read against.
        product = str(row.get("product") or "")
        if product in PRODUCTS:
            entry["product"] = product
            entry["addon"] = str(row.get("addon") or "")[:40]
        row_version = (str(row.get("product_version") or "")
                       or str((products or data.get("products") or {}).get(product) or "")
                       or "?") if product in PRODUCTS else version
        content = str(row.get("content") or "")
        if content and entry.get("version") and not _new_capture(
                entry, content, row_version, settings):
            # The same pictures and the same problems: the issue shows
            # them already. Only where this box keeps them has moved.
            entry["capture"] = str(row.get("capture") or "")[:20]
            entry["last_seen"] = seen_at
            entry.pop("unlooked", None)
            continue
        entry.update({
            "stream": stream, "rolling": rolling,
            # Cut on a word, never mid-word (`clip`): these are what the
            # issue says, and a slice ended the owner's words mid-word.
            "where": clip(where, 200), "what": clip(what, 300),
            "detail": clip(str(row.get("detail") or ""), 400),
            "body": clip(str(row.get("body") or ""), 20_000),
            "health": f"{health.get('state') or '?'}"
                      + (f" — {health.get('reason')}" if health.get("reason") else ""),
            "abridged": abridged,
        })
        if fresh:
            if entry.get("cleared_noted"):
                entry["returned"] = True
                entry["returned_at"] = seen_at
                entry["cleared_noted"] = False
            if row_version != entry.get("version") or not entry.get("version_since"):
                # The first sighting on this release, which is what a
                # closed report is reopened against (`_follow_up`).
                entry["version_since"] = seen_at
            entry.update(last_seen=seen_at, version=row_version,
                         seen=int(entry.get("seen") or 0) + 1)
            day = _day(seen_at)
            days = [d for d in (entry.get("days") or []) if isinstance(d, str)]
            if day not in days:
                days.append(day)
            entry["days"] = days[-MAX_DAYS:]
        entry.setdefault("version", row_version)
        entry.pop("unlooked", None)
        if "impact" in row:
            entry["impact"] = _clean_impact(row.get("impact"))
        # The machine half's own fields (`blocks`), where a stream has them
        # apart from its body; `compose` reads them back out of the body
        # for a stream that does not.
        for key, cap in (("owner_words", streams_owner_chars()), ("done_when", 1500),
                         ("log_excerpt", 8000)):
            if isinstance(row.get(key), str) and row[key].strip():
                entry[key] = clip(row[key].strip(), cap)
        if isinstance(row.get("canary"), dict):
            entry["canary"] = row["canary"]
            entry["canary_final"] = bool(row.get("final"))
        if isinstance(row.get("corpus"), dict):
            entry["corpus_entry"] = row["corpus"]
        # A report about a screen of the panel. The label tells the cloud to
        # look at that pane: a Screens issue brings the house's own pictures
        # of it, and anything else is driven and photographed on a fixture.
        entry["ux"] = row.get("ux") is True
        if isinstance(row.get("gallery"), list):
            entry["gallery"] = _clean_gallery(row["gallery"])
            entry["capture"] = str(row.get("capture") or "")[:20]
            entry["content"] = content
        if int(row.get("add_to") or 0) > 0:
            entry["add_to"] = int(row["add_to"])
    # What this pass could not look at: its reports stay, and say nothing.
    if unread:
        for entry in all_reports(data).values():
            if (isinstance(entry, dict) and entry.get("stream") == stream
                    and entry.get("fp") not in seen_now
                    and product_of(entry) in unread):
                entry["unlooked"] = True
    if products:
        known = data.setdefault("products", {})
        for name, ver in products.items():
            if name in PRODUCTS and ver:
                known[name] = str(ver)[:40]
    if refused:
        turned = data.get("refused") if isinstance(data.get("refused"), dict) else {}
        data["refused"] = {"count": int(turned.get("count") or 0) + refused, "at": now}
    elif waiting < MAX_QUEUE:
        data.pop("refused", None)
    _prune(data)
    if verdicts is not None and refiled:
        _vsave(verdicts)
    data["swept_at"] = now
    # The release this house runs, read by `awaiting_update` and the
    # scorecard: the one number that says whether a fix has arrived.
    if version_tuple(version):
        data["version"] = version
    data.setdefault("last_run", {})[stream] = now
    _save(data)
    aliases.save()
    STATE["last_sweep"] = now
    out = {"stream": stream, "rows": len(seen_now), "added": added,
           "stood_down": stood_down, "refiled": refiled}
    return {**out, "refused": refused, "note": FULL_WORDS} if refused else out


def _waits(entry: dict) -> bool:
    """Whether a written report has yet to be sent. A rolling issue is not
    counted: there is one of each, whatever the day brings."""
    return entry.get("state") in ("pending", "ready") and not entry.get("rolling")


def _adopt_screens(data: dict, fp: str, row: dict, version: str, now: float) -> dict | None:
    """The Screens issue a product already has, moved to the one key it now
    keeps across releases. There used to be one per release: the newest
    filed is the issue from here on (the others are closed as replaced by
    it), one that never left is replaced by this capture, and one deleted
    for this very release stays deleted until the next."""
    items = data["items"]
    owner, last = _rolling_owner(row), _digest(f"screens|{row.get('key')}:{version}")
    deleted = _deleted(data, last) or (items.get(last) or {}).get("state") == "discarded"
    mine = [e for e in items.values() if isinstance(e, dict)
            and e.get("stream") == "screens" and _rolling_owner(e) == owner]
    filed = [e for e in mine if e.get("state") == "sent" and int(e.get("issue") or 0) > 0]
    for e in mine:
        if e.get("state") in ("pending", "ready", "discarded"):
            items.pop(e["fp"], None)
    if filed:
        entry = max(filed, key=lambda e: (float(e.get("last_seen") or 0), int(e["issue"])))
        items.pop(entry["fp"], None)
        entry.update(fp=fp, adopted=len(filed) > 1)
    elif deleted:
        entry = {"fp": fp, "first_seen": now, "seen": 0}
    else:
        return None
    if deleted:
        _keep_earlier(entry)
        entry.update(state="discarded", version=version)
    items[fp] = entry
    return entry


def _new_capture(entry: dict, content: str, version: str, settings: dict) -> bool:
    """Whether a product's new pictures and measurements differ from what
    its issue shows, with the report put back in line to be sent when they
    do. A new release's pictures wait for a press exactly as a new report
    does, whatever was said about the last release's."""
    newer = version != entry.get("version")
    if entry.get("state") == "sent" and content == entry.get("content_sent"):
        return False
    _keep_earlier(entry)
    if newer:
        entry["state"] = "pending" if settings["review"] else "ready"
        entry.pop("error", None)
    elif entry.get("state") == "sent":
        entry["state"] = "ready"
    return True


def _keep_earlier(entry: dict) -> None:
    """Before a product's pictures are replaced: each one's own path (an
    unchanged one is never sent again, so it stays under the release it was
    taken on), and the phone pictures of the release they show."""
    from . import after, screens  # noqa: PLC0415 — both import from here
    uploaded = entry.get("uploaded") or {}
    version, shots = str(entry.get("version") or "dev"), {}
    for g in entry.get("gallery") or []:
        up = uploaded.get(g.get("name")) or {}
        if up.get("sha") != g.get("sha"):
            continue
        up.setdefault("path", screens.repo_path(version, g["name"], product_of(entry)))
        if (g.get("width"), g.get("scheme")) == (after.VIEW[0], after.VIEW[3]):
            shots[g["screen"]] = up["path"]
    if shots:
        rows = [r for r in entry.get("earlier") or [] if r.get("version") != version]
        entry["earlier"] = (rows + [{"version": version, "shots": shots}])[-MAX_EARLIER:]


def streams_owner_chars() -> int:
    from . import streams  # noqa: PLC0415 — streams imports this module's peers
    return streams.OWNER_WORDS_CHARS


def _reopen_for_refile(entry: dict, old: dict, settings: dict, now: float) -> None:
    """A report the cloud called noise that came back after its stand-down
    ended: a fresh report, filed as a NEW issue (never a comment on the
    closed one, which the cloud has already answered), that says it was
    declined before and links the old issue."""
    entry.update(
        state="pending" if settings.get("review") else "ready",
        previous_issue=int(old.get("issue") or 0),
        previous_verdict=str(old.get("verdict") or ""),
        previous_at=float(old.get("at") or 0))
    for key in ("issue", "issue_url", "sent_at", "created_here", "body_digest",
                "stood_down", "verdict", "verdict_at", "closed_at", "cleared_noted",
                "returned", "error", "owner", "fixed_in", "noted_version"):
        entry.pop(key, None)


# ---------------------------------------------------------------------------
# The schedule and the caps
# ---------------------------------------------------------------------------

def _seen_at(row: dict, now: float) -> float:
    """When a row says it was last true, never later than now; ``now`` for
    a row that does not say (every stream but Morph's)."""
    try:
        at = float(row.get("seen_at") or 0)
    except (TypeError, ValueError):
        at = 0.0
    return min(at, now) if at > 0 else now


def _epoch(iso) -> float:
    """GitHub's ``2026-10-19T01:43:19Z`` as an epoch; 0 when unreadable."""
    try:
        return float(calendar.timegm(time.strptime(str(iso), "%Y-%m-%dT%H:%M:%SZ")))
    except (TypeError, ValueError):
        return 0.0


def _day(now: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(now))


def due_streams(now: float | None = None) -> list[str]:
    """The streams whose schedule says a pass is owed now."""
    now = now or time.time()
    settings = load_settings()
    if not settings.get("enabled"):
        return []
    data = _load()
    last = data.get("last_run") or {}
    slowed = _vload()["slowed"]
    out = []
    for name in STREAMS:
        hours = effective_hours((settings.get("schedule") or {}).get(name) or 0,
                                name in slowed)
        if not hours or not (settings.get("streams") or {}).get(name):
            continue
        since = now - float(last.get(name) or 0)
        if since >= hours * 3600:
            out.append(name)
        elif (name == "screens" and since >= SCREENS_RELEASE_GAP_H * 3600
              and (unphotographed(data) or screens_left(data))):
            # A release nobody has looked at is owed now, not next week, and
            # so are the screens a pass ran out of time for. A schedule of
            # "only when asked" is still only when asked.
            out.append(name)
    return out


def unphotographed(data: dict | None = None) -> bool:
    """Whether the release this house runs has no Screens capture of
    brAIn's own panel yet. The release is the queue's `version`, stamped by
    every sweep; one that is not a version (a dev build, a queue never
    swept) is never "new", so it cannot drive a capture."""
    data = _load() if data is None else data
    running = str(data.get("version") or "")
    if not version_tuple(running):
        return False
    shot = data.get("photographed") if isinstance(data.get("photographed"), dict) else {}
    return str(shot.get("version") or "") != running


def screens_left(data: dict | None = None) -> list[str]:
    """The capture targets (`screen_targets` keys) the last Screens pass
    did not finish, for the next pass to take first (#890)."""
    data = _load() if data is None else data
    left = data.get("screens_left")
    return [str(k) for k in left if isinstance(k, str)] if isinstance(left, list) else []


def note_screens_left(keys) -> None:
    """Record what a Screens pass did not finish; an empty list clears it.
    While anything is left, the stream is owed another pass after
    `SCREENS_RELEASE_GAP_H` hours (`due_streams`). Never raises."""
    keys = [str(k)[:80] for k in keys or () if k][:100]
    try:
        with _LOCK:
            data = _load()
            if keys:
                data["screens_left"] = keys
            elif "screens_left" in data:
                data.pop("screens_left", None)
            else:
                return
            _save(data)
    except Exception as exc:  # noqa: BLE001 — accounting must not fail a pass
        log.warning("devloop: could not record the screens left: %s", said(exc))


def sections_taken(data: dict | None = None) -> dict:
    """When each section of ⚙ was last photographed, by its screen's slug:
    a pass takes the ones it is longest since (`own_screens.for_pass`)."""
    data = _load() if data is None else data
    taken = data.get("sections_taken")
    return dict(taken) if isinstance(taken, dict) else {}


def note_sections_taken(slugs, now: float | None = None) -> None:
    """Record the sections of ⚙ a Screens pass got to, one this house does
    not show included, or it would hold its turn for ever. Never raises."""
    from . import own_screens  # noqa: PLC0415
    slugs = [s for s in slugs or () if s.startswith(own_screens.SECTION_PREFIX)]
    if not slugs:
        return
    try:
        with _LOCK:
            data = _load()
            there = {row[0] for row in own_screens.every()}
            taken = {s: at for s, at in sections_taken(data).items() if s in there}
            taken.update(dict.fromkeys(slugs, round(now or time.time())))
            data["sections_taken"] = taken
            _save(data)
    except Exception as exc:  # noqa: BLE001 — accounting must not fail a pass
        log.warning("devloop: could not record the sections photographed: %s", said(exc))


def note_photographed(version: str, now: float | None = None) -> None:
    """Record that Screens photographed brAIn's own panel on ``version``,
    which is also the stream seeing again: `note_blind`'s record goes, and
    the Faults stream's row with it. Never raises."""
    try:
        with _LOCK:
            data = _load()
            data["photographed"] = {"version": str(version or "")[:40],
                                    "at": now or time.time()}
            if isinstance(data.get("blind"), dict):
                data["blind"].pop("screens", None)
            _save(data)
    except Exception as exc:  # noqa: BLE001 — accounting must not fail a pass
        log.warning("devloop: could not record the screens capture: %s", exc)


def note_blind(stream: str, reason: str, why: str = "",
               now: float | None = None) -> None:
    """Record that a stream could not look, and why.

    A Screens pass that was skipped or failed used to answer only the press
    that asked for it: a scheduled one filed nothing and said nothing, so a
    month with no panel audit read, on the house and in the cloud, as a
    month with nothing to report. This record is what `blind_rows` hands
    the Faults stream and what ⚙ › Developer says under the stream
    (`blind_notes`). One record per stream: a new reason class replaces
    the old one, the same one counts up. Never raises."""
    if reason not in BLIND_REASONS.get(stream, {}):
        return
    now = now or time.time()
    try:
        with _LOCK:
            data = _load()
            seen = data.setdefault("blind", {})
            row = seen.get(stream) if isinstance(seen.get(stream), dict) else {}
            same = row.get("reason") == reason
            seen[stream] = {
                "reason": reason, "why": str(why or "")[:200],
                "since": float(row.get("since") or now) if same else now,
                "at": now,
                "count": (int(row.get("count") or 0) if same else 0) + 1,
                "version": str(data.get("version") or "")[:40]}
            _save(data)
    except Exception as exc:  # noqa: BLE001 — accounting must not fail a pass
        log.warning("devloop: could not record that %s could not look: %s",
                    stream, exc)


def _blind(data: dict | None = None) -> dict:
    data = _load() if data is None else data
    seen = data.get("blind") if isinstance(data.get("blind"), dict) else {}
    return {k: v for k, v in seen.items()
            if isinstance(v, dict) and v.get("reason") in BLIND_REASONS.get(k, {})}


# The fault row a pass where Home Assistant did not answer files
# (`reports.faults`), and the reason class that is the same outage.
HA_DOWN_ROW = ("Home Assistant", "did not answer")
HA_DOWN_REASON = "ha"


def blind_rows(data: dict | None = None,
               faults: list[dict] | None = None) -> list[dict]:
    """The streams that could not look, as fault rows. `where|what` is the
    stream and the reason class, so it is one issue for as long as it
    lasts, and Faults (which clears) tells it "not seen since" once the
    stream sees again. Only while the stream is on: a switched-off stream
    is not failing to look.

    A stream that could not look because Home Assistant did not answer is
    that outage, not a fault of the stream: with ``faults`` (the rows the
    Faults stream is about to file) it is said on their "Home Assistant
    did not answer" row and files nothing of its own. Without that row it
    files only once it has happened on a second try — one refusal is a
    restart the checks pass did not happen to see, and ⚙ › Developer
    still says it under the stream (`blind_notes`)."""
    out = []
    ha_row = next((r for r in faults or ()
                   if (r.get("where"), r.get("what")) == HA_DOWN_ROW), None)
    for stream, row in _blind(data).items():
        if not stream_on(stream):
            continue
        count = int(row.get("count") or 1)
        if row["reason"] == HA_DOWN_REASON:
            if ha_row is not None:
                # Ahead of the lists of reads and checks, which the row
                # already cuts at its length: Core's own words, then this.
                said, sep, lists = str(ha_row.get("detail") or "").partition(" — ")
                ha_row["detail"] = (
                    f"{said} — the {BLIND_WHERE[stream]} stream could not "
                    "photograph anything" + (f"; {lists}" if sep else ""))
                continue
            if count < 2:
                continue
        detail = (f"{count} {'try' if count == 1 else 'tries'} since "
                  f"{_date(row.get('since'))}, the last on {_date(row.get('at'))}"
                  + (f" on brAIn {row['version']}" if row.get("version") else "")
                  + ". This stream filed nothing meanwhile, so its silence is "
                    "not a clean result."
                  + (f" It said: {row['why']}" if row.get("why") else ""))
        out.append({"where": BLIND_WHERE[stream],
                    "what": BLIND_WHAT[stream].format(
                        reason=BLIND_REASONS[stream][row["reason"]]),
                    "detail": detail, "seen_at": float(row.get("at") or 0)})
    return out


def blind_notes(data: dict | None = None) -> dict:
    """``{stream: sentence}`` for ⚙ › Developer: the same fact in plain
    words, under the stream's own row."""
    out = {}
    for stream, row in _blind(data).items():
        count = int(row.get("count") or 1)
        out[stream] = (
            "Could not look on the last try: "
            + BLIND_REASONS[stream][row["reason"]]
            + (f" ({count} tries since {_date(row.get('since'))})" if count > 1 else "")
            + ". Nothing was sent for it. It tries again within "
            + f"{SCREENS_RELEASE_GAP_H} hours, and while the Faults stream "
              "is on it is reported there.")
    return out


# ---------------------------------------------------------------------------
# The Walkthrough's looks, one app at a time
# ---------------------------------------------------------------------------

def walk_state(data: dict | None = None) -> dict:
    """``{app: {"at", "version", "rows", "error"}}``: when each app was
    last looked at, on which of its versions, and what came of it."""
    data = _load() if data is None else data
    seen = data.get("walks") if isinstance(data.get("walks"), dict) else {}
    return {k: dict(v) for k, v in seen.items()
            if k in WALK_APPS and isinstance(v, dict)}


def note_walk(app: str, version: str, rows: int = 0, error: str = "",
              now: float | None = None) -> None:
    """Record one look at one app. A look that failed keeps the version
    the last GOOD look saw, so the app is still owed one, and moves `at`,
    so it goes to the back of the queue rather than taking every pass's
    first run. Never raises."""
    if app not in WALK_APPS:
        return
    try:
        with _LOCK:
            data = _load()
            seen = data.setdefault("walks", {})
            row = seen.get(app) if isinstance(seen.get(app), dict) else {}
            seen[app] = {"at": now or time.time(),
                         "version": str(row.get("version") or "")[:40] if error
                         else str(version or "")[:40],
                         "rows": 0 if error else max(0, int(rows or 0)),
                         "error": str(error or "")[:200]}
            _save(data)
    except Exception as exc:  # noqa: BLE001 — accounting must not fail a pass
        log.warning("devloop: could not record the look at %s: %s", app, exc)


def walks_due(apps: list[dict], switched: dict, state: dict | None = None,
              everything: bool = False) -> list[str]:
    """Which apps a Walkthrough pass looks at, in order.

    ``apps`` is ``[{"key", "installed", "version"}]`` as the panel found
    them; ``switched`` is the settings' `walks`. An app is owed a look when
    it is installed, switched on, and its version is not the one last
    looked at: looking again at a release already looked at files the same
    reports and spends a run on it. ``everything`` (the stream's own Run
    button) drops the version rule. Oldest-looked first, never-looked
    before all, so when the day's run cap covers two apps of five, the
    next pass starts with the three that waited."""
    state = walk_state() if state is None else state
    due = []
    for position, app in enumerate(apps or []):
        key = str(app.get("key") or "")
        if key not in WALK_APPS or not app.get("installed") or not (switched or {}).get(key):
            continue
        last = state.get(key) or {}
        if not everything and last.get("version") \
                and str(last.get("version")) == str(app.get("version") or ""):
            continue
        due.append((float(last.get("at") or 0), position, key))
    return [key for _at, _position, key in sorted(due)]


def runs_left(now: float | None = None) -> int:
    """How many Claude-run passes today's cap still allows."""
    now = now or time.time()
    used = _load().get("runs") or {}
    count = int(used.get("count") or 0) if used.get("day") == _day(now) else 0
    return max(0, int(load_settings().get("max_runs_per_day") or 0) - count)


def spend_run(now: float | None = None) -> bool:
    """Take one Claude-run pass from today's cap, or say there is none."""
    now = now or time.time()
    with _LOCK:
        if runs_left(now) <= 0:
            return False
        data = _load()
        used = data.get("runs") or {}
        count = int(used.get("count") or 0) if used.get("day") == _day(now) else 0
        data["runs"] = {"day": _day(now), "count": count + 1}
        _save(data)
    return True


def mark_run(stream: str, now: float | None = None) -> None:
    """Stamp a stream as run without filing anything (a pass that found
    nothing still ran, and must not be asked again until it is due)."""
    with _LOCK:
        data = _load()
        data.setdefault("last_run", {})[stream] = now or time.time()
        _save(data)


def issues_today(data: dict | None = None, now: float | None = None) -> dict[int, float]:
    """The issues this house opened in the last 24 hours that the day's
    limit counts, ``{number: when}``: every one it created, still on the
    list or not, less the streams the limit leaves alone (`UNCAPPED`)."""
    data = _load() if data is None else data
    now = now or time.time()
    made = data.get("created") if isinstance(data.get("created"), list) else []
    rows = [(r.get("issue"), r.get("at"), r.get("stream"))
            for r in made if isinstance(r, dict)]
    rows += [(e.get("issue"), e.get("sent_at"), e.get("stream"))
             for e in all_reports(data).values() if isinstance(e, dict) and e.get("created_here")]
    return {int(number): float(at) for number, at, stream in rows
            if number and stream not in UNCAPPED and now - float(at or 0) < 86400}


def _limited(entry: dict) -> bool:
    """Whether sending this one opens an issue the day's limit counts."""
    return entry.get("stream") not in UNCAPPED and not entry.get("add_to")


def _prune(data: dict) -> None:
    items: dict = data["items"]
    # What may go: what a person deleted, what a newer issue replaced, then
    # the longest quiet of what was sent. Never a report that has not left
    # yet, and never the one issue a rolling stream keeps rewriting.
    order = {"discarded": 0, "retired": 0, "sent": 1}
    may = [fp for fp, e in items.items() if not isinstance(e, dict) or (
        e.get("state") not in ("pending", "ready")
        and not (e.get("state") == "sent" and e.get("rolling")
                 and e.get("stream") != "canary"))]
    if len(items) <= MAX_QUEUE:
        return

    def rank(fp: str) -> tuple:
        e = items[fp] if isinstance(items[fp], dict) else {}
        return (order.get(e.get("state"), 0), e.get("last_seen") or 0)
    gone = data.get("gone") if isinstance(data.get("gone"), dict) else {}
    for fp in sorted(may, key=rank)[:len(items) - MAX_QUEUE]:
        entry = items.pop(fp, None)
        # A filed report keeps its issue: the oldest sent report is the
        # first pruned, and it is exactly the fixed one whose row a window
        # still holds, so forgetting it filed that row as a new issue
        # every night once the old one was past the marker search.
        if (isinstance(entry, dict) and int(entry.get("issue") or 0) > 0
                and not entry.get("rolling")):
            gone.pop(fp, None)
            gone[fp] = {k: entry[k] for k in KEEP_WHEN_PRUNED if k in entry}
            if entry.get("stream") in ("look", "unmet"):
                for key, pattern in (("done_when", _DONE_RE), ("owner_words", _OWNER_RE)):
                    if text := _field(entry, key, pattern):
                        gone[fp][key] = clip(text, KEEP_WORDS_CHARS)
        # And a deleted one that it was deleted, with nothing of what it
        # said: forgetting that offered it again, or sent it unasked where
        # reports go without a press. A Screens one keeps the release whose
        # pictures were turned down: the next release's are asked about.
        elif isinstance(entry, dict) and entry.get("state") == "discarded":
            gone.pop(fp, None)
            gone[fp] = {"fp": fp, "state": "discarded",
                        **({"version": entry.get("version")} if entry.get("rolling") else {})}
    # Past its own limit, a report the cloud has not answered yet stays the
    # longest: its answer has nowhere else to be kept.
    for fp in sorted(gone, key=lambda k: isinstance(gone[k], dict)
                     and int(gone[k].get("issue") or 0) > 0
                     and gone[k].get("verdict") in (None, "open")
                     )[:max(0, len(gone) - MAX_GONE)]:
        gone.pop(fp, None)
    if gone:
        data["gone"] = gone


def _deleted(data: dict, fp: str) -> bool:
    """Whether ``fp`` is a report a person deleted that has been pruned."""
    kept = (data.get("gone") or {}).get(fp)
    return isinstance(kept, dict) and kept.get("state") == "discarded" \
        and int(kept.get("issue") or 0) <= 0


def _filed_before(data: dict, fp: str) -> bool:
    """Whether `_restore` would bring ``fp`` back: filed or deleted before."""
    return fp in (data.get("gone") or {}) or fp in (_vload().get("resolved") or {})


def _restore(data: dict, fp: str, now: float) -> dict | None:
    """The queue entry of a report already filed or deleted, rebuilt for a
    row seen again after the entry was pruned: from what `_prune` kept, or else
    from the cloud's verdict on its issue (an entry pruned before the
    queue kept anything). None for a report never filed or deleted."""
    gone = data.get("gone")
    kept = gone.pop(fp, None) if isinstance(gone, dict) else None
    if isinstance(kept, dict) and int(kept.get("issue") or 0) > 0:
        return {**kept, "fp": fp, "state": "sent"}
    if isinstance(kept, dict) and kept.get("state") == "discarded":
        return {"first_seen": now, "seen": 0, **kept}
    row = (_vload().get("resolved") or {}).get(fp)
    if not isinstance(row, dict) or int(row.get("issue") or 0) <= 0:
        return None
    verdict = str(row.get("verdict") or "closed")
    # When it was closed; a verdict read back before the close was kept is
    # dated by when the house first read it, which is never earlier than
    # the close, so nothing older reads as after it.
    closed_at = float(row.get("closed_at") or row.get("at") or now)
    entry = {"fp": fp, "stream": str(row.get("stream") or "faults"),
             "state": "sent", "issue": int(row["issue"]), "first_seen": now,
             "seen": 0, "sent_at": float(row.get("at") or now),
             "verdict": verdict, "closed_at": closed_at,
             # Read as it stood when it was closed: gone quiet (the queue
             # prunes the least recently seen first) and already told so.
             # A row dated before the close is then not a sighting, and
             # one after it is the report back again, said on this issue;
             # left unset, an old row stood as the last sighting and a
             # new one could not read as having come back.
             "last_seen": closed_at, "cleared_noted": True}
    if row.get("fixed_in"):
        entry["fixed_in"] = str(row["fixed_in"])
    return entry


# ---------------------------------------------------------------------------
# Composing — the one function the preview and the sender both call
# ---------------------------------------------------------------------------

def _date(epoch) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(float(epoch or 0)))


def _clean_gallery(rows: list) -> list[dict]:
    from . import screens  # noqa: PLC0415 — screens imports scrub from here
    out = []
    for r in rows[:60]:
        if not isinstance(r, dict) or not screens.SHOT_RE.match(str(r.get("name") or "")):
            continue
        out.append({"name": r["name"], "screen": str(r.get("screen") or "")[:60],
                    "width": int(r.get("width") or 0),
                    "scheme": "dark" if r.get("scheme") == "dark" else "light",
                    "sha": str(r.get("sha") or "")[:64]})
    return out


def _gallery_lines(entry: dict) -> list[str]:
    """The pictures, one row per screen and a column per view. Built from
    the catalog's own labels and the links GitHub gave back, and never
    through the aliases: a link renamed by them leads nowhere."""
    gallery = entry.get("gallery") or []
    if not gallery:
        return []
    uploaded = entry.get("uploaded") or {}
    views: list[tuple[int, str]] = []
    screens_seen: list[str] = []
    cells: dict[tuple[str, int, str], str] = {}
    for g in gallery:
        view = (int(g.get("width") or 0), str(g.get("scheme") or "light"))
        if view not in views:
            views.append(view)
        if g["screen"] not in screens_seen:
            screens_seen.append(g["screen"])
        up = uploaded.get(g["name"]) or {}
        url = up.get("url") if up.get("sha") == g.get("sha") else ""
        cells[(g["screen"],) + view] = (
            f"![{g['screen']}, {view[0]}px {view[1]}]({url})" if url
            else "not sent: the picture is no longer on this box" if g.get("lost")
            else f"`{g['name']}` (sent with the issue)")
    head = "| Screen | " + " | ".join(f"{w}px {sch}" for w, sch in views) + " |"
    lines = ["## Screens", "", head, "|---" * (len(views) + 1) + "|"]
    for name in screens_seen:
        lines.append(f"| {name} | " + " | ".join(
            cells.get((name, w, sch), "—") for w, sch in views) + " |")
    return lines + [""]


_DONE_RE = re.compile(r"\*\*Done when:\*\*[ \t]*(.+?)(?:\n\s*\n|\Z)", re.S)
_OWNER_RE = re.compile(r"The owner said:\n\n((?:>[^\n]*(?:\n|\Z))+)")
_LOG_RE = re.compile(r"<summary>Add-on log[^<]*</summary>\s*```\n(.*?)\n```", re.S)


def product_slug(entry: dict) -> str:
    """``brain`` for brAIn's own reports (Morph's included), else the
    sibling add-on's slug as its config.yaml names it."""
    spec = spec_by_name(product_of(entry))
    return str(spec["key"]) if spec else "brain"


def _field(entry: dict, key: str, pattern: re.Pattern) -> str:
    """A field a stream stored apart, else read out of its body."""
    value = str(entry.get(key) or "").strip()
    if value:
        return value
    m = pattern.search(str(entry.get("body") or ""))
    if not m:
        return ""
    text = m.group(1)
    if key == "owner_words":
        text = "\n".join(re.sub(r"^> ?", "", ln) for ln in text.rstrip("\n").split("\n"))
    return text.strip()


def evidence_refs(entry: dict) -> list[str]:
    """What the issue carries beside its words, by name: each picture's
    path in the reports repository, and the sections a fix is aimed at."""
    from . import screens  # noqa: PLC0415 — screens imports scrub from here
    refs: list[str] = []
    uploaded = entry.get("uploaded") or {}
    for g in entry.get("gallery") or []:
        up = uploaded.get(g.get("name")) or {}
        if up.get("sha") == g.get("sha"):
            refs.append(up.get("path") or screens.repo_path(
                entry.get("version", "dev"), g["name"], product_of(entry)))
    body = str(entry.get("body") or "")
    if "from the run journal" in body:
        refs.append("body:journal")
    if entry.get("log_excerpt") or _LOG_RE.search(body):
        refs.append("body:log_excerpt")
    if entry.get("abridged"):
        refs.append("body:diagnostics")
    return refs


def _typed(entry: dict, key: str) -> bool:
    """Whether ``entry[key]`` is the owner's own words (a look filed as
    typed carries them as its `what`), which are cleaned strictly."""
    owner = " ".join(_field(entry, "owner_words", _OWNER_RE).split())
    text = " ".join(str(entry.get(key) or "").split()).rstrip("…").strip()
    return bool(owner and text and text in owner)


def block_object(entry: dict, clean, strict=None) -> dict:
    """The ``brain-devloop`` block's object (plan 3.2), every string already
    through ``clean`` — the scrub and the aliases the human half got.
    ``strict`` cleans the person's typed words and the log, where no name
    is ever read as an ordinary word (`Aliases.apply(strict=True)`)."""
    strict = strict or clean

    def opt(text: str, fn=clean):
        return fn(text) if text else None
    return {
        "v": 1,
        "fp": str(entry.get("fp") or ""),
        "stream": str(entry.get("stream") or "faults"),
        "product": product_slug(entry),
        "release": clean(str(entry.get("version") or "?")),
        "where": clean(str(entry.get("where") or "")),
        "what": (strict if _typed(entry, "what") else clean)(str(entry.get("what") or "")),
        # A string always (the cloud requires one); "" when nobody wrote
        # the line. Only the two quoted fields are null when absent.
        "done_when": opt(_field(entry, "done_when", _DONE_RE)) or "",
        "evidence_refs": evidence_refs(entry),
        "owner_words": opt(_field(entry, "owner_words", _OWNER_RE), strict),
        "log_excerpt": opt(_field(entry, "log_excerpt", _LOG_RE), strict),
    }


def _fit(human: list[str], block: str) -> str:
    """The body with its block whole: GitHub cuts a body at its limit, and
    a cut block is no block (`blocks.parse_block` refuses its digest), so
    the human half is what is shortened."""
    room = github.MAX_BODY - len(block) - 200
    text = "\n".join(human)
    if len(text) > room:
        text = text[:max(0, room)] + "\n\n…(cut to fit)"
        if text.count("```") % 2:
            text += "\n```"
    return text + "\n\n" + block if block else text


def compose(entry: dict, aliases: Aliases | None = None) -> dict:
    """``{"title", "body"}`` exactly as they would be sent."""
    aliases = aliases or Aliases.load()

    def clean(text: str) -> str:
        return aliases.apply(scrub(text))

    def strict(text: str) -> str:
        return aliases.apply(scrub(text), strict=True)

    if entry.get("add_to"):
        return _compose_addition(entry, strict)
    where = clean(entry.get("where", ""))
    what = (strict if _typed(entry, "what") else clean)(entry.get("what", ""))
    title = clip(f"[{where}] {what}" if where else what, 120)
    if entry.get("stream") == "canary":
        return _compose_canary(entry, title, clean)
    lines = [
        github.MARKER.format(fp=entry.get("fp", "")),
        ("Filed by brAIn's development loop from a house that switched it "
         + "on. Entity ids, names and rooms are replaced with stable aliases, "
         + "and what looks like a credential or an address is removed."),
        "",
        f"**Where:** {where}",
        f"**What:** {what}",
    ]
    if entry.get("detail"):
        lines.append(f"**Detail:** {clean(entry['detail'])}")
    if entry.get("previous_issue"):
        lines.append(
            f"**Filed again:** #{int(entry['previous_issue'])} was closed as "
            f"{str(entry.get('previous_verdict') or 'declined').replace('_', ' ')} "
            f"on {_date(entry.get('previous_at'))}. This came back after its "
            "stand-down ended, so it is filed again rather than kept silent.")
    # A rolling issue is rewritten when what it says changes, so it carries
    # no impact counts: they move every pass.
    if not entry.get("rolling"):
        lines += [""] + [clean(line) for line in _impact_lines(entry)]
    if entry.get("body"):
        lines += ["", clean(entry["body"])]
    if entry.get("gallery"):
        lines += [""] + _gallery_lines(entry)
    lines += ["", "| | |", "|---|---|",
              f"| {product_of(entry)} | {clean(entry.get('version', '?'))} |",
              f"| First seen | {_date(entry.get('first_seen'))} |"]
    # A rolling issue is rewritten only when what it says changes, so it
    # carries no per-pass counter: one would make every pass a rewrite.
    if not entry.get("rolling"):
        lines += [f"| Last seen | {_date(entry.get('last_seen'))} |",
                  f"| Seen on | {int(entry.get('seen') or 0)} passes |"]
    lines += [f"| Health | {clean(entry.get('health', '?'))} |", ""]
    if entry.get("abridged"):
        lines += [
            "<details><summary>Diagnostics (abridged)</summary>",
            "",
            "```json",
            clean(entry["abridged"]),
            "```",
            "</details>",
        ]
    lines += ["", f"Stream: `{entry.get('stream') or 'faults'}`"]
    block = blocks.make_block("devloop", block_object(entry, clean, strict))
    if isinstance(entry.get("corpus_entry"), dict):
        from . import corpus  # noqa: PLC0415
        block += "\n\n" + corpus.block(entry["corpus_entry"], clean)
    return {"title": title, "body": _fit(lines, block)}


def _compose_addition(entry: dict, strict) -> dict:
    """More about a report already filed, as the one comment it is sent as.
    All of it is cleaned the way a person's typed words are."""
    lines = [github.MARKER.format(fp=entry.get("fp", "")),
             f"More from this house, on {product_of(entry)} "
             f"{strict(str(entry.get('version') or '?'))}:",
             "", strict(entry.get("body", ""))]
    return {"title": f"A comment on #{int(entry['add_to'])}", "body": _fit(lines, "")}


def _deep_clean(value, clean):
    if isinstance(value, str):
        return clean(value)
    if isinstance(value, list):
        return [_deep_clean(v, clean) for v in value]
    if isinstance(value, dict):
        return {k: _deep_clean(v, clean) for k, v in value.items()}
    return value


def canary_object(entry: dict, clean) -> dict:
    """The ``brain-canary`` block's object, its words cleaned. Its
    ``product`` is the identity the cloud matches to the add-on a merged
    pull request bumped, so it is the product's slug and never passes
    through the aliases (`product_slug`)."""
    raw = dict(entry.get("canary") or {})
    raw.pop("digest", None)
    obj = _deep_clean(raw, clean)
    obj["v"] = 1
    obj["product"] = product_slug(entry)
    return obj


CANARY_LEAD = (
    "Filed by brAIn's development loop: how this house has run since "
    "it installed this release. Measured, not judged by a model; "
    "rewritten every hour of the window, with the verdict posted at "
    "its end, or at once on a regression.")


def _compose_canary(entry: dict, title: str, clean) -> dict:
    """A canary issue: the house's health on one release, as one sentence
    for a person and the ``brain-canary`` block the cloud reverts by."""
    obj = canary_object(entry, clean)
    # The title the cloud reads the product and release off, from the
    # block itself, so the two always agree.
    title = clip(f"[canary] {obj['product']} {obj.get('release') or '?'}", 120)
    lines = [github.MARKER.format(fp=entry.get("fp", "")),
             CANARY_LEAD, ""]
    if entry.get("body"):
        lines += [clean(entry["body"]), ""]
    lines += ["Stream: `canary`"]
    return {"title": title, "body": _fit(lines, blocks.make_block("canary", obj))}


# ---------------------------------------------------------------------------
# The person's presses
# ---------------------------------------------------------------------------

def listing() -> list[dict]:
    rows = []
    data = _load()
    links = {e.get("issue"): e.get("issue_url") for e in all_reports(data).values()
             if isinstance(e, dict) and e.get("issue_url")}
    for e in data["items"].values():
        if not isinstance(e, dict):
            continue
        row = {k: e.get(k) for k in (
            "fp", "stream", "where", "what", "state", "seen", "first_seen", "last_seen",
            "issue", "issue_url", "error", "cleared_noted", "verdict", "stood_down")}
        row["impact"] = impact_score(e)
        row["limited"] = _limited(e)
        if e.get("add_to") and e.get("state") == "sent":
            # The issue its comment is on.
            row.update(issue=e["add_to"], issue_url=links.get(e["add_to"]))
        rows.append(row)
    # What is waiting is listed most impactful first: the order it is sent.
    order = {"pending": 0, "ready": 1, "sent": 2, "discarded": 3}
    rows.sort(key=lambda r: (order.get(r["state"], 9), -r["impact"],
                             -(r["last_seen"] or 0)))
    return rows


def preview(fp: str) -> dict | None:
    if not FP_RE.match(fp or ""):
        return None
    entry = _load()["items"].get(fp)
    if not isinstance(entry, dict):
        return None
    doc = compose(entry)
    # The pictures that would go with it, served from this box so the
    # review is of exactly what is sent (`api/devloop/screen/...`).
    if entry.get("gallery") and entry.get("capture"):
        doc["images"] = [{"src": f"api/devloop/screen/{entry['capture']}/{g['name']}",
                          "label": f"{g['screen']}, {g['width']}px {g['scheme']}"}
                         for g in entry["gallery"] if not g.get("lost")]
    return doc


def reported() -> list[dict]:
    """What the next Claude run is told is already reported: the list, and
    the filed reports it has dropped, which came back as new issues in
    other words once the list had no room for them."""
    data = _load()
    return [{k: e.get(k) for k in ("fp", "stream", "where", "what", "state", "last_seen")}
            for e in all_reports(data).values() if isinstance(e, dict) and not e.get("add_to")]


def waiting_captures() -> set[str]:
    """The captures whose pictures a report not sent yet still needs."""
    return {str(e.get("capture")) for e in _load()["items"].values()
            if isinstance(e, dict) and e.get("state") in ("pending", "ready")
            and e.get("capture")}


def add_to_refusal(number: int) -> str:
    """Why nothing can be added to issue ``number``, in words, or "". Only
    an issue this house filed and the cloud still has open: a comment on
    a closed one is read by nobody, and a number from anywhere else is
    somebody else's report."""
    data = _load()
    entry = next((e for e in all_reports(data).values() if isinstance(e, dict)
                  and int(e.get("issue") or 0) == number), None)
    done = next((r for r in _vload()["resolved"].values() if isinstance(r, dict)
                 and int(r.get("issue") or 0) == number), None)
    verdict = str((entry or {}).get("verdict") or (done or {}).get("verdict") or "open")
    if (entry or {}).get("state") == "retired":
        verdict = "closed"
    if entry is None and done is None:
        return (f"#{number} is not a report this house filed, so brAIn cannot add to it. "
                "Leave add_to out to file a report of its own.")
    if verdict != "open":
        said_as = {"not_brain": "not brAIn's", "duplicate": "a duplicate"}.get(verdict, verdict)
        return (f"#{number} is closed" + (f" as {said_as}" if verdict != "closed" else "")
                + f", and nobody reads a comment there. File a new report that names #{number}.")
    return ""


def filed_today(where: str, now: float | None = None) -> dict | None:
    """The first report with this title kept in the last day and still
    open, sent or waiting, or None. One that was deleted or closed is no
    reason to keep the next one back."""
    now = now or time.time()
    title = " ".join(str(where or "").casefold().split())
    same = [e for e in all_reports().values() if isinstance(e, dict)
            and e.get("state") in ("pending", "ready", "sent") and not e.get("rolling")
            and e.get("verdict") in (None, "open")
            and " ".join(str(e.get("where") or "").casefold().split()) == title
            and now - float(e.get("first_seen") or 0) < 86400]
    return min(same, key=lambda e: float(e.get("first_seen") or 0)) if title and same else None


def mark(fp: str, state: str) -> bool:
    """Send (``ready``) or Discard (``discarded``) one fingerprint."""
    if not FP_RE.match(fp or "") or state not in ("ready", "discarded"):
        return False
    with _LOCK:
        data = _load()
        entry = data["items"].get(fp)
        if not isinstance(entry, dict) or entry.get("state") == "sent":
            return False
        entry["state"] = state
        entry.pop("error", None)
        _save(data)
    return True


# ---------------------------------------------------------------------------
# Sending
# ---------------------------------------------------------------------------

def send_due(now: float | None = None) -> dict:
    """Send what is ready and say what changed on what was sent. Never raises.

    One pass at a time. A caller that finds one running waits behind it,
    and one that finds somebody waiting already has nothing to add: the
    pass that waits starts after this call and reads the list then."""
    if not _NEXT.acquire(blocking=False):
        return {"waiting": "a pass is running, and the next one is waiting"}
    try:
        _SENDING.acquire()
    finally:
        _NEXT.release()
    try:
        return _send_due(now or time.time())
    except Exception as exc:  # noqa: BLE001 — see the module docstring
        log.warning("devloop send failed: %s", exc)
        STATE["error"] = f"send failed: {said(exc)}"[:300]
        return {"error": STATE["error"]}
    finally:
        _SENDING.release()


def _send_order(entry: dict) -> tuple:
    """New reports before follow-ups, and among them what somebody wrote or
    brAIn measured before a gallery, which is minutes of uploading. Most
    impactful first, so a day's limit is spent on what matters."""
    ready = entry.get("state") == "ready"
    return (not ready, bool(entry.get("gallery")) if ready else False,
            -impact_score(entry) if ready else 0,
            entry.get("first_seen") or 0, entry.get("fp") or "")


def _next_up(done: set) -> tuple[dict | None, dict]:
    """The next report this pass has to look at, as the file holds it now:
    a report kept while the last one was sent takes its place in the
    order, and one deleted meanwhile is not sent."""
    with _LOCK:
        data = _load()
    work = [e for fp, e in data["items"].items() if isinstance(e, dict) and fp not in done
            and (e.get("state") == "ready" or (e.get("state") == "sent" and e.get("issue")))]
    return (min(work, key=_send_order) if work else None), data


def _send_due(now: float) -> dict:
    if not enabled():
        return {"skipped": "the development loop is off"}
    settings = load_settings()
    token, repo = read_token(), settings["repo"]
    if not token or not repo:
        STATE["error"] = "set a repository and a token to send"
        return {"skipped": STATE["error"]}
    with _LOCK:
        data, verdicts = _load(), _vload()
    rows = all_reports(data)
    # The cloud's answers come back on their own clock: a day with nothing
    # to send used to read none, and it was the quiet days that needed them.
    refresh = (any(int(e.get("issue") or 0) > 0 for e in rows.values() if isinstance(e, dict))
               and now - float(verdicts.get("at") or 0) >= VERDICT_INTERVAL_S)
    if not refresh and _next_up(set())[0] is None and not any(_unposted(e) for e in rows.values()):
        STATE["error"] = ""
        return {"sent": 0, "updated": 0}
    ok, why = github.check_repo(token, repo)
    if not ok:
        STATE["error"] = why
        return {"error": why}
    was_said = copy.deepcopy(verdicts)
    if refresh:
        before = copy.deepcopy(rows)
        _refresh_verdicts(token, repo, rows, verdicts, now)
        _keep([(before[fp], e) for fp, e in rows.items() if isinstance(e, dict)],
              (was_said, verdicts))
    stood = live_stood(verdicts["stood_down"], now, settings)
    sent = updated = capped = 0
    # Every ready report goes in this pass (#797: "If there is an issue to
    # send, just send it") — there is no per-pass ceiling, and no daily cap
    # unless the owner set one (0 is none). That cap counts only issues
    # this house CREATED (`issues_today`): a fingerprint found again by its
    # marker, a comment and a rewritten scorecard file nothing new.
    limit = int(settings.get("max_issues_per_day") or 0)
    done: set[str] = set()
    while True:
        entry, data = _next_up(done)
        if entry is None:
            break
        done.add(entry["fp"])
        was = copy.deepcopy(entry)
        running = running_for(entry, str(data.get("version") or ""), data.get("products"))
        fresh = entry["state"] == "ready"
        if fresh:
            if _stand_down(entry, stood):
                pass
            elif entry.get("add_to"):
                updated += _add_comment(token, repo, entry, now)
            elif int(entry.get("issue") or 0) > 0:
                updated += _renew(token, repo, entry)
            elif (limit > 0 and _limited(entry)
                    and len(issues_today(data, now)) >= limit):
                capped += 1
            elif _file(token, repo, entry, now, verdicts):
                sent += 1
        elif entry.get("rolling"):
            # A Screens issue changes only with a new capture, which comes
            # back as a report to send (`_new_capture`).
            if entry.get("stream") != "screens":
                updated += _rewrite(token, repo, entry)
        else:
            updated += _follow_up(token, repo, entry, now, running=running)
            updated += _held_check(token, repo, entry, now, running, verdicts)
        _keep([(was, entry)], (was_said, verdicts))
        if entry.get("state") != "sent":
            continue
        if entry.get("stream") == "canary" and _post_canary_final(token, repo, entry):
            updated += 1
        if entry.get("rolling") and (fresh or entry.get("adopted")):
            updated += _retire_superseded(token, repo, entry)
        _keep([(was, entry)])
    updated += _held_dropped(token, repo, now, verdicts, was_said)
    # The owner's answers to "is this fixed?", posted after the follow-ups
    # so a "Not fixed" reopen is the last word on the issue this pass.
    updated += _post_owner_answers(token, repo)
    STATE.update(last_send=now, error="")
    return {"sent": sent, "updated": updated, "capped": capped}


def _refresh_verdicts(token: str, repo: str, items: dict, v: dict,
                      now: float) -> None:
    """Read back what the cloud said about every filed report, and decide
    which streams are noise. A listing that fails leaves the old verdicts
    standing and is asked again next tick: "I could not look" is not
    "nothing changed"."""
    tracked: dict[int, dict] = {}
    for entry in items.values():
        if isinstance(entry, dict) and int(entry.get("issue") or 0) > 0:
            tracked[int(entry["issue"])] = entry
    if not tracked:
        return
    rows, err = github.list_issues(token, repo)
    if err or rows is None:
        log.info("devloop: could not read the verdicts: %s", err)
        return
    by_number = {int(r.get("number") or 0): r for r in rows}
    # Older than the listing reaches: the open ones first, then the ones
    # asked about longest ago. Always the lowest numbers was the same few
    # closed ones every hour, and an open one past them was never read.
    old = [n for n in tracked if n not in by_number]
    old.sort(key=lambda n: (tracked[n].get("verdict") not in (None, "open"),
                            float(tracked[n].get("asked_at") or 0), n))
    for number in old[:VERDICT_GETS_PER_PASS]:
        tracked[number]["asked_at"] = now
        issue, _ = github.get_issue(token, repo, number)
        if issue:
            by_number[number] = issue
    resolved, stood = v["resolved"], v["stood_down"]
    for number, entry in tracked.items():
        issue = by_number.get(number)
        if not issue:
            continue
        verdict = verdict_of(issue)
        fp, stream = entry["fp"], str(entry.get("stream") or "faults")
        first = None
        if verdict == "duplicate":
            held = (v.get("held") or {}).get(fp)
            # The first issue's verdict, or, when it was forgotten while the
            # second one was open, the install record that still names it.
            first = next((r for r in (
                resolved.get(fp),
                {"verdict": "fixed", "issue": held.get("issue"),
                 "fixed_in": held.get("fixed_in"), "at": held.get("installed_at")}
                if isinstance(held, dict) else None)
                if isinstance(r, dict) and r.get("verdict") not in (None, "duplicate")
                and 0 < int(r.get("issue") or 0) < number), None)
        if first is not None:
            # A second issue for one fingerprint, closed as the duplicate it
            # is: the report goes back to the first issue, which keeps its
            # verdict, so a real recurrence is said there and nothing else
            # is. (A queue that forgot the first issue filed the second.)
            entry.update(issue=int(first["issue"]), verdict=str(first["verdict"]),
                         verdict_at=now, closed_at=float(first.get("closed_at")
                                                          or first.get("at") or now))
            if first.get("fixed_in"):
                entry["fixed_in"] = str(first["fixed_in"])
            entry.pop("issue_url", None)
            continue
        if verdict != entry.get("verdict"):
            entry["verdict_at"] = now
        entry["verdict"] = verdict
        entry["closed_at"] = _epoch(issue.get("closed_at")) if verdict != "open" else 0
        if verdict == "open":
            # Only this issue's own verdict: a second issue for the same
            # fingerprint, still open, does not erase what the first was.
            if int((resolved.get(fp) or {}).get("issue") or 0) in (0, number):
                resolved.pop(fp, None)
        else:
            old = resolved.get(fp) or {}
            same = old.get("verdict") == verdict
            row = {"stream": stream, "verdict": verdict, "issue": number,
                   "at": old.get("at") if same else now,
                   "closed_at": entry["closed_at"],
                   # What was filed, so the next run can be told what was
                   # turned down after the queue entry itself is pruned.
                   "where": clip(str(entry.get("where") or old.get("where") or ""), 120),
                   "what": clip(str(entry.get("what") or old.get("what") or ""), 200)}
            if same:
                for k in ("reason", "reason_tries", "fixed_in", "fixed_in_tries"):
                    if k in old:
                        row[k] = old[k]
            resolved[fp] = row
            if row.get("fixed_in"):
                entry["fixed_in"] = row["fixed_in"]
        # The days a stand-down lasts are counted from the verdict, so a
        # verdict read again an hour later keeps its first date (it was
        # restamped every hour, which made 90 days never end).
        since = [float(row.get("at") or 0) for row in stood.values()
                 if row.get("fp") == fp and row.get("issue") == number
                 and row.get("verdict") == verdict and float(row.get("at") or 0) > 0]
        for key in [k for k, row in stood.items() if row.get("fp") == fp]:
            stood.pop(key)
        if verdict in NOISE and stream in STAND_DOWN_STREAMS:
            for key in stand_down_keys(stream, fp, entry.get("where")
                                       or (resolved.get(fp) or {}).get("where") or ""):
                stood[key] = {"fp": fp, "stream": stream, "verdict": verdict,
                              "issue": number, "at": min(since) if since else now}
    # A report still waiting for a press that the cloud has since called
    # noise (under its title) is not one anybody needs to review.
    live = live_stood(stood, now)
    for entry in items.values():
        if isinstance(entry, dict) and entry.get("state") in ("pending", "ready"):
            _stand_down(entry, live)
    _fetch_reasons(token, repo, resolved)
    _fetch_fixed_in(token, repo, resolved, tracked)
    _evaluate_slow(v, now)
    v["at"] = now


def _first_line(text: str) -> str:
    """A closing comment's first line of prose: markdown markers, blank
    lines and whitespace taken off, cut on a word."""
    for line in str(text or "").splitlines():
        line = re.sub(r"^[\s>#-]+", "", re.sub(r"\*\*|__|`", "", line)).strip()
        if line:
            return clip(" ".join(line.split()), REASON_CHARS)
    return ""


def _fetch_reasons(token: str, repo: str, resolved: dict) -> None:
    """Why the cloud closed a report as noise: the first line of its
    closing comment. One request per closed report, at most
    REASONS_PER_PASS a pass, and only for the streams whose next run is
    told. A comment GitHub would not hand over is asked again on a later
    pass, REASON_TRIES times, and then the label stands in for the reason —
    a verdict with no reason is still worth showing, and asking for ever is
    not."""
    asked = 0
    for row in sorted(resolved.values(), key=lambda r: -float(r.get("at") or 0)):
        if asked >= REASONS_PER_PASS:
            break
        if (row.get("verdict") not in NOISE or row.get("reason")
                or row.get("stream") not in STAND_DOWN_STREAMS):
            continue
        asked += 1
        body, err = github.last_comment(token, repo, int(row.get("issue") or 0))
        if body is None:
            row["reason_tries"] = int(row.get("reason_tries") or 0) + 1
            if row["reason_tries"] < REASON_TRIES:
                log.info("devloop: could not read why #%s was closed: %s",
                         row.get("issue"), err)
                continue
        row["reason"] = _first_line(body or "") or f"labelled {row['verdict']}"
        row.pop("reason_tries", None)


def _fetch_fixed_in(token: str, repo: str, resolved: dict,
                    tracked: dict[int, dict]) -> None:
    """Which release each fixed report's fix shipped in, read once off the
    cloud's closing comment. A comment with no version in it (a hand
    close) is asked for REASON_TRIES times and then left as unknown, and
    unknown is never read as "already here": `_follow_up` and
    `awaiting_update` both treat it as could-not-tell."""
    asked = 0
    for fp, row in sorted(resolved.items(), key=lambda kv: -float(kv[1].get("at") or 0)):
        if asked >= FIXED_IN_PER_PASS:
            break
        if (row.get("verdict") != "fixed" or row.get("fixed_in")
                or int(row.get("fixed_in_tries") or 0) >= REASON_TRIES):
            continue
        asked += 1
        body, err = github.last_comment(token, repo, int(row.get("issue") or 0))
        entry = tracked.get(int(row.get("issue") or 0))
        want = product_of(entry) if isinstance(entry, dict) else ""
        matches = list(FIXED_IN_RE.finditer(body or ""))
        # A batch comment can name two products; the one this report is
        # about wins, and any is better than none.
        m = next((x for x in matches if x.group(1) == want), None) \
            or (matches[0] if matches else None)
        if not m:
            row["fixed_in_tries"] = int(row.get("fixed_in_tries") or 0) + 1
            if body is None:
                log.info("devloop: could not read which release fixed #%s: %s",
                         row.get("issue"), err)
            continue
        row["fixed_in"] = m.group(2)
        row.pop("fixed_in_tries", None)
        if isinstance(entry, dict) and entry.get("fp") == fp:
            entry["fixed_in"] = m.group(2)


def awaiting_update(items: dict | None = None, version: str = "",
                    products: dict | None = None) -> list[dict]:
    """Fixed reports whose fix is in a release this house does not run
    yet: the issue, what it was about, the release it needs and how long
    it has waited. A fix nothing has installed is not a fix that held,
    and until this the cloud read that silence as success."""
    if items is None:
        data = _load()
        items, version = all_reports(data), version or str(data.get("version") or "")
        products = products if products is not None else data.get("products")
    out = []
    for entry in items.values():
        if not isinstance(entry, dict) or entry.get("verdict") != "fixed":
            continue
        need = entry.get("fixed_in")
        if not need or running_at_least(
                running_for(entry, version, products), need) is not False:
            continue
        out.append({"issue": int(entry.get("issue") or 0),
                    "product": product_of(entry),
                    "what": clip(str(entry.get("what") or ""), 120),
                    "fixed_in": str(need),
                    "since": float(entry.get("closed_at") or 0)})
    out.sort(key=lambda r: (r["fixed_in"], r["issue"]))
    return out


def cloud_last_seen(v: dict | None = None) -> float:
    """When the cloud last closed one of this house's reports: the newest
    close among the verdicts read back, or 0 when none has been. A loop
    whose cloud half has stopped answering looks, from the house, exactly
    like one whose reports are all still open; this is what tells them
    apart."""
    v = _vload() if v is None else v
    return max((float((r or {}).get("at") or 0)
                for r in (v.get("resolved") or {}).values()
                if isinstance(r, dict)), default=0.0)


def rejected() -> list[dict]:
    """The reports the cloud closed as noise, with what they said and why
    they were closed: what `streams.rejected_block` shows the next run."""
    return [dict(r) for r in _vload()["resolved"].values()
            if isinstance(r, dict) and r.get("verdict") in NOISE
            and r.get("stream") in STAND_DOWN_STREAMS]


def note_unreadable(stream: str, why: str, now: float | None = None) -> None:
    """Count a Claude stream's reply that could not be read. It used to be
    dropped as if the run had found nothing, which reads the same as a run
    that looked and had nothing to say; this is what tells them apart in
    the status the panel shows. Never raises."""
    if stream not in STREAMS:
        return
    try:
        with _LOCK:
            data = _load()
            seen = data.setdefault("unreadable", {})
            row = seen.get(stream) if isinstance(seen.get(stream), dict) else {}
            seen[stream] = {"count": int(row.get("count") or 0) + 1,
                            "at": now or time.time(), "why": str(why or "")[:200]}
            _save(data)
    except Exception as exc:  # noqa: BLE001 — accounting must not fail a pass
        log.warning("devloop: could not count an unreadable %s reply: %s",
                    stream, exc)


def _stand_down(entry: dict, stood: dict) -> bool:
    """Discard a report the cloud already called noise, saying which issue
    said so. True when it was."""
    if entry.get("stream") not in STAND_DOWN_STREAMS:
        return False
    keys = stand_down_keys(entry["stream"], entry["fp"],
                           entry.get("where") or "") & stood.keys()
    if not keys:
        return False
    match = stood[sorted(keys)[0]]
    entry.update(state="discarded",
                 stood_down=f"{match.get('verdict')} on #{match.get('issue')}")
    return True


def _window(v: dict, stream: str) -> list[dict]:
    after = float(v["unslowed"].get(stream) or 0)
    rows = [dict(r, fp=fp) for fp, r in v["resolved"].items()
            if r.get("stream") == stream and float(r.get("at") or 0) > after]
    rows.sort(key=lambda r: (float(r.get("at") or 0), r["fp"]))
    return rows[-SLOW_WINDOW:]


def _evaluate_slow(v: dict, now: float) -> None:
    """Slowed is derived, every refresh: it holds while the window is
    mostly noise and lifts itself the pass it is not."""
    slowed = v["slowed"]
    for stream in STREAMS:
        window = _window(v, stream)
        noise = sum(1 for r in window if r.get("verdict") in NOISE)
        if len(window) >= SLOW_WINDOW and noise >= SLOW_NOISE_SHARE * SLOW_WINDOW:
            row = slowed.setdefault(stream, {"since": now})
            row.update(noise=noise, of=len(window), why=(
                f"{noise} of its last {len(window)} closed reports were declined, "
                "not brAIn's, or duplicates, so it runs half as often"))
        else:
            slowed.pop(stream, None)


def unslow(stream: str) -> bool:
    """A person putting a slowed stream back to its own schedule. It is not
    slowed again until reports resolved after this press say so."""
    if stream not in STREAMS:
        return False
    with _LOCK:
        v = _vload()
        ats = [float(r.get("at") or 0) for r in v["resolved"].values()
               if r.get("stream") == stream]
        v["unslowed"][stream] = max(ats, default=0.0)
        was = v["slowed"].pop(stream, None)
        _vsave(v)
    return was is not None


def usefulness(v: dict | None = None) -> dict:
    """Per stream: issues this house filed, and what the cloud said about
    the ones it closed."""
    v = v if v is not None else _vload()
    out = {name: {"filed": int(v["filed"].get(name) or 0),
                  **{verdict: 0 for verdict in VERDICTS}} for name in STREAMS}
    for row in v["resolved"].values():
        counts = out.get(str(row.get("stream")))
        if counts is not None and row.get("verdict") in counts:
            counts[row["verdict"]] += 1
    return out


def _upload_gallery(token: str, repo: str, entry: dict) -> bool:
    """Put the entry's pictures in the repository before the issue that
    shows them. A picture already there with the same bytes is not sent
    again. GitHub refusing one stops the issue until it takes it: an issue
    pointing at pictures that are not there is a page of broken images. A
    picture this box no longer has is left out and said (`_gallery_lines`),
    because waiting for it held the measured problems back for good."""
    gallery = entry.get("gallery") or []
    if not gallery:
        return True
    from . import screens  # noqa: PLC0415
    from . import data_dir  # noqa: PLC0415
    uploaded = dict(entry.get("uploaded") or {})
    for g in gallery:
        if (uploaded.get(g["name"]) or {}).get("sha") == g.get("sha"):
            continue
        path = screens.local_file(data_dir(), entry.get("capture", ""), g["name"])
        data = path.read_bytes() if path is not None else b""
        if hashlib.sha256(data).hexdigest() != g.get("sha"):
            # Gone from this box, or no longer the file that was redacted.
            # Neither comes back by waiting, so the issue goes without it
            # and says so in its place; a changed file is never sent.
            g["lost"] = True
            continue
        g.pop("lost", None)
        where = screens.repo_path(entry.get("version", "dev"), g["name"], product_of(entry))
        url, err = github.put_file(
            token, repo, where, data,
            f"brAIn screens: {g['screen']} at {g['width']}px {g['scheme']}")
        if err:
            entry["error"] = err
            return False
        uploaded[g["name"]] = {"sha": g["sha"], "url": url, "path": where}
    entry["uploaded"] = {g["name"]: uploaded[g["name"]] for g in gallery
                         if g["name"] in uploaded}
    return True


def _rewrite(token: str, repo: str, entry: dict) -> bool:
    """A rolling issue is one issue whose body is the current answer: the
    body is rewritten when what it says has changed, and never commented
    on — a scorecard with a comment a day is a scorecard nobody reads."""
    doc = _aliased(lambda aliases: compose(entry, aliases))
    digest = _digest(doc["body"])
    if digest == entry.get("body_digest"):
        return False
    ok, err = github.update_issue(token, repo, int(entry.get("issue") or 0),
                                  doc["title"], doc["body"])
    if not ok:
        entry["error"] = err
        return False
    entry["body_digest"] = digest
    entry.pop("error", None)
    return True


def _renew(token: str, repo: str, entry: dict) -> bool:
    """A new capture, put on the issue its product already has: its title,
    its pictures and its measurements, open again if it had been closed.
    Before one issue was kept for each product, every release opened a new
    one whatever had been said about the last."""
    if not _upload_gallery(token, repo, entry):
        return False
    doc = _aliased(lambda aliases: compose(entry, aliases))
    ok, err = github.update_issue(token, repo, int(entry["issue"]),
                                  doc["title"], doc["body"], reopen=True)
    if not ok:
        entry["error"] = err
        return False
    entry.update(state="sent", body_digest=_digest(doc["body"]),
                 content_sent=entry.get("content"), verdict="open", closed_at=0)
    entry.pop("error", None)
    return True


def _add_comment(token: str, repo: str, entry: dict, now: float) -> bool:
    """What `report_bug` was asked to add to a filed report, posted as one
    comment. The newest comment is read first: a panel stopped between the
    post and the save says it once, not twice."""
    number = int(entry["add_to"])
    last, err = github.last_comment(token, repo, number)
    if last is None:
        entry["error"] = err
        return False
    if github.MARKER.format(fp=entry["fp"]) not in last:
        doc = _aliased(lambda aliases: compose(entry, aliases))
        ok, err = github.comment(token, repo, number, doc["body"])
        if not ok:
            entry["error"] = err
            return False
    entry.update(state="sent", sent_at=now)
    entry.pop("error", None)
    return True


def _addon_labels(entry: dict) -> list[str]:
    """``devloop:<key>`` for a report about another BRUH add-on, which is
    how the cloud routine knows the directory its fix belongs in."""
    spec = spec_by_name(product_of(entry))
    return [f"devloop:{spec['key']}"] if spec and entry.get("stream") != "morph" else []


def _file(token: str, repo: str, entry: dict, now: float,
          verdicts: dict | None = None) -> bool:
    was = copy.deepcopy(entry)
    number, err = github.find_issue(token, repo, entry["fp"])
    if err:
        entry["error"] = err
        return False
    if number and number == int(entry.get("previous_issue") or 0):
        # The marker found the issue the cloud closed as noise. A report
        # back after its stand-down is a new issue that names that one.
        number = None
    if number:
        issue, err = github.get_issue(token, repo, number)
    else:
        if not _upload_gallery(token, repo, entry):
            return False
        doc = _aliased(lambda aliases: compose(entry, aliases))
        issue, err = github.create_issue(
            token, repo, doc["title"], doc["body"],
            labels=[github.LABEL, f"devloop:{entry.get('stream') or 'faults'}"]
            + (["devloop:ux"] if entry.get("ux") is True else [])
            + _addon_labels(entry))
        if issue:
            entry["created_here"] = True
            entry["body_digest"] = _digest(doc["body"])
            if verdicts is not None:
                stream = str(entry.get("stream") or "faults")
                verdicts["filed"][stream] = int(verdicts["filed"].get(stream) or 0) + 1
    if err or not issue:
        entry["error"] = err or "GitHub did not return the issue"
        return False
    entry.update(state="sent", issue=int(issue.get("number") or 0),
                 issue_url=str(issue.get("html_url") or ""), sent_at=now,
                 noted_version=entry.get("version"), cleared_noted=False,
                 returned=False)
    entry.pop("error", None)
    if entry.get("created_here"):
        # Kept before anything else is asked of GitHub: a panel stopped
        # here has filed this report and knows its number.
        entry["content_sent"] = entry.get("content")
        _keep([(was, entry)], opened={"at": now, "issue": entry["issue"],
                                      "stream": str(entry.get("stream") or "faults")})
    elif entry.get("gallery"):
        return _renew(token, repo, entry)
    return True


def _unposted(entry) -> bool:
    """Whether a report carries an answer of the owner's not posted yet."""
    owner = entry.get("owner") if isinstance(entry, dict) else None
    return isinstance(owner, dict) and not owner.get("posted") \
        and int(entry.get("issue") or 0) > 0


OWNER_NOTE_CHARS = 400


def owner_answer(fp: str, accepted: bool, note: str = "",
                 now: float | None = None) -> bool:
    """Record the owner's answer to "is this fixed?" on the queue entry;
    the next send pass posts it (`_post_owner_answers`): a press must not
    wait on GitHub."""
    if not FP_RE.match(fp or ""):
        return False
    with _LOCK:
        data = _load()
        entry = all_reports(data).get(fp)
        if not isinstance(entry, dict) or not int(entry.get("issue") or 0):
            return False
        entry["owner"] = {"verdict": "held" if accepted else "not_fixed",
                          "note": clip(str(note or ""), OWNER_NOTE_CHARS),
                          "at": now or time.time(), "posted": False}
        _save(data)
    return True


def forget_owner_answer(fp: str) -> bool:
    """Undo: an answer not yet posted is dropped; one already posted
    stands, and the next answer is posted beside it."""
    if not FP_RE.match(fp or ""):
        return False
    with _LOCK:
        data = _load()
        entry = all_reports(data).get(fp)
        if not isinstance(entry, dict) or not isinstance(entry.get("owner"), dict):
            return False
        if entry["owner"].get("posted"):
            return False
        entry.pop("owner", None)
        _save(data)
    return True


def _post_owner_answers(token: str, repo: str) -> int:
    """The owner's verdict on a fix, as the comment the cloud reads: a
    confirmation, or "Not fixed" with their words and the issue reopened
    so the next run's drain takes it. Their words are aliased and
    scrubbed exactly as an issue body is."""
    with _LOCK:
        data = _load()
    posted = 0
    for entry in all_reports(data).values():
        if not _unposted(entry):
            continue
        was = copy.deepcopy(entry)
        owner = entry["owner"]
        number = int(entry.get("issue") or 0)
        # The release the house runs now, which is what the owner answered
        # about; the entry's own version is the release the report was
        # last SEEN on, and a request has never been seen since it was
        # filed.
        product = product_of(entry)
        version = (running_for(entry, str(data.get("version") or ""), data.get("products"))
                   or str(entry.get("version") or "?"))
        if owner.get("verdict") == "held":
            text, reopen = f"The owner confirms this is fixed on {product} {version}.", False
        else:
            words = _aliased(lambda aliases: aliases.apply(
                scrub(str(owner.get("note") or "")), strict=True))
            text = f"Not fixed on {product} {version}" + (f": {words}" if words else ".")
            reopen = True
        ok, err = github.comment(token, repo, number, text, reopen=reopen)
        if ok:
            owner["posted"] = True
            owner["posted_at"] = time.time()
            if reopen:
                entry.update(verdict="open", closed_at=0)
            entry.pop("error", None)
            posted += 1
        else:
            entry["error"] = err
        _keep([(was, entry)])
    return posted


def _rolling_owner(entry: dict) -> str:
    """Whose rolling issue an entry is: `product_of`, except that Morph's
    screens are an issue of their own although Morph ships in brAIn's
    release (so `product_of` answers brAIn for them). Their ``where``
    names Morph, as every Morph row's does."""
    product = product_of(entry)
    if product == "brAIn" and str((entry or {}).get("where") or "").startswith("Morph"):
        return "Morph"
    return product


def _retire_superseded(token: str, repo: str, newest: dict) -> int:
    """Close the stream's older rolling issues once a new one is filed.

    The scorecard is one issue PER RELEASE, so every update filed a new one
    and left the last beside it, open for ever: ten scorecards in the open
    list, nine of them about releases no house runs. The newest is the
    answer; the older ones are history, closed with a pointer to it.

    Only the same add-on's: the Screens stream files one rolling issue per
    add-on, and filing Morph's closed brAIn's (and every other add-on's)
    as "Superseded" by an issue about something else."""
    with _LOCK:
        items = _load()["items"]
    closed = failed = 0
    owner = _rolling_owner(newest)
    for entry in items.values():
        if (isinstance(entry, dict) and entry.get("stream") == "canary"
                and (entry.get("canary") or {}).get("verdict") != "healthy"):
            # A canary that regressed, or whose window never ended, is what
            # the cloud reverts by: never closed as merely superseded.
            continue
        if (not isinstance(entry, dict) or entry.get("fp") == newest.get("fp")
                or entry.get("stream") != newest.get("stream")
                or _rolling_owner(entry) != owner
                or not entry.get("rolling") or entry.get("state") != "sent"
                or not int(entry.get("issue") or 0)
                or int(entry["issue"]) == int(newest.get("issue") or 0)):
            continue
        ok, err = github.close_issue(
            token, repo, int(entry["issue"]),
            f"Superseded by #{newest.get('issue')} ({owner} "
            f"{newest.get('version') or '?'}).")
        was = copy.deepcopy(entry)
        if ok:
            entry["state"] = "retired"
            entry.pop("error", None)
            closed += 1
        else:
            entry["error"] = err
            failed += 1
        _keep([(was, entry)])
    if not failed:
        newest.pop("adopted", None)
    return closed


def _follow_up(token: str, repo: str, entry: dict, now: float,
               running: str = "") -> bool:
    """One comment, when there is something to say: it stopped, it came
    back, or it is still happening on a newer version. Dates and versions
    only — nothing composed from the house.

    A CLOSED report is the cloud's decision, and three rules keep the house
    from arguing with it by accident. **A noise verdict is final**:
    not-brAIn, duplicate and declined are never commented on or reopened —
    a restart owed after every install is still not brAIn's, however often
    it is seen, and a person who disagrees reopens it by hand. **A fixed
    report is reopened only on evidence**: its fault went away and came
    back after the close, or has been seen for `REOPEN_AFTER_S` on a release
    first seen AFTER the close — so a row a window still holds from before
    the fix says nothing. **Anything else
    says nothing either**, and the house asks again next pass."""
    number = int(entry.get("issue") or 0)
    last_seen = float(entry.get("last_seen") or 0)
    absent = now - last_seen
    version = str(entry.get("version") or "?")
    product = product_of(entry)
    text, reopen = "", False
    # "Not seen" is a claim only a sweep that LOOKED can make: with the
    # stream switched off nothing was looking, and silence is not the
    # fault going away (`clear_resolved`'s rule).
    stream = str(entry.get("stream") or "faults")
    if not STREAMS.get(stream, {}).get("clears"):
        # A request, an idea or a gap is said once; whether it stopped is
        # not a question the stream can answer.
        return False
    if entry.get("verdict") in NOISE:
        return False
    looked = stream_on(stream) and not entry.get("unlooked")
    fixed_in = str(entry.get("fixed_in") or "")
    # Whether the fix is installed is asked of the release the house RUNS
    # (the queue's, stamped by every sweep), never the one the fault was
    # last seen on: a fault that stopped was last seen on the old release
    # by definition.
    running = running or (version if product == "brAIn" else "")
    arrived = running_at_least(running, fixed_in) if fixed_in else None
    if looked and absent >= CLEAR_AFTER_S and not entry.get("cleared_noted"):
        if entry.get("verdict") == "fixed" and arrived:
            # The fix is installed and the fault stopped: the one sentence
            # that closes the loop, said as the claim it is.
            text = (f"Held: not seen since {_date(entry.get('last_seen'))} "
                    f"on {product} {running} (fixed in {fixed_in}).")
        else:
            text = (f"Not seen since {_date(entry.get('last_seen'))} "
                    f"({product} {version}).")
        entry["cleared_noted"] = True
    elif absent < CLEAR_AFTER_S and (entry.get("returned")
                                     or version != entry.get("noted_version")):
        verdict = entry.get("verdict")
        closed_at = float(entry.get("closed_at") or 0)
        if verdict in (None, "open"):
            # Not yet read back this hour: ask, once, and keep the answer.
            issue, err = github.get_issue(token, repo, number)
            if err or not issue:
                entry["error"] = err
                return False
            verdict = verdict_of(issue)
            closed_at = _epoch(issue.get("closed_at")) if verdict != "open" else 0
            entry.update(verdict=verdict, closed_at=closed_at)
            if verdict in NOISE:
                return False
        if verdict != "open":
            if verdict == "fixed" and arrived is False:
                # The fix shipped in a release this house does not run
                # yet. Seeing the fault on the OLD release says nothing
                # about the fix, so nothing is said and nothing reopened;
                # `awaiting_update` is where the wait is reported.
                return False
            since = float(entry.get("version_since") or 0)
            # Gone for two days and seen again after the close is a fault
            # that came back; a row that never went away has to outlast a
            # day on a release first seen after the close.
            came_back = (entry.get("returned")
                         and float(entry.get("returned_at") or 0) > closed_at)
            persisted = since > closed_at and last_seen - since >= REOPEN_AFTER_S
            if not (came_back or persisted):
                # Not evidence yet: say nothing, and look again next pass.
                return False
            reopen = True
            entry["came_back_at"] = now
            text = (f"Back again on {product} {version} after this was closed "
                    f"(last seen {_date(entry.get('last_seen'))}).")
        elif entry.get("returned"):
            text = f"Back again on {product} {version}."
        else:
            text = f"Still happening on {product} {version}."
        entry["returned"] = False
        entry["noted_version"] = version
    if not text:
        return False
    ok, err = github.comment(token, repo, number, text, reopen=reopen)
    if not ok:
        entry["error"] = err
        return False
    if reopen:
        entry.update(verdict="open", closed_at=0)
    if not text.startswith("Not seen since"):
        # A fault that is still happening is read from its BODY, and the
        # body was written once: "18 findings are still waiting" stood for
        # ten days while the count moved, so nobody could aim a fix at it.
        # The current numbers go in with the comment that says it is live.
        doc = _aliased(lambda aliases: compose(entry, aliases))
        digest = _digest(doc["body"])
        if digest != entry.get("body_digest"):
            done, _ = github.update_issue(token, repo, number, doc["title"], doc["body"])
            if done:
                entry["body_digest"] = digest
    entry.pop("error", None)
    return True


def iso(epoch) -> str:
    """An instant as the blocks carry it: UTC, ISO 8601, to the second."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(epoch or 0)))


def _held_check(token: str, repo: str, entry: dict, now: float, running: str,
                verdicts: dict) -> bool:
    """Seven days after the house installs a fix, say once whether its fault
    stayed silent (plan 1.3): a ``brain-held`` comment, ``held: true`` when
    nothing was seen since the install, ``held: false`` the moment it is
    seen again inside the seven days. Only a stream that can tell silence
    from not looking (`clears`) is asked, and ``true`` is said only while
    that stream is on and looked. True when a comment was posted."""
    stream = str(entry.get("stream") or "faults")
    if not STREAMS.get(stream, {}).get("clears"):
        return False
    fp = str(entry.get("fp") or "")
    fixed_in = str(entry.get("fixed_in") or "")
    held = verdicts.setdefault("held", {})
    rec = held.get(fp)
    if (isinstance(rec, dict) and fixed_in and rec.get("fixed_in") != fixed_in
            and entry.get("verdict") == "fixed"):
        rec = None  # fixed again in a newer release: a new fix to hold
    if not isinstance(rec, dict):
        if entry.get("verdict") != "fixed" or not fixed_in \
                or running_at_least(running, fixed_in) is not True:
            return False
        # The first pass that saw the house running the fix: the install.
        held[fp] = {"fixed_in": fixed_in, "installed_at": now, "at": now,
                          "product": product_of(entry), "stream": stream,
                          "issue": int(entry.get("issue") or 0)}
        return False
    if rec.get("posted"):
        return False
    installed = float(rec.get("installed_at") or now)
    seen_after = (float(entry.get("last_seen") or 0) > installed
                  and running_at_least(entry.get("version"), rec["fixed_in"]) is True)
    if seen_after:
        ok_held = False
    elif now - installed >= HELD_DAYS * 86400:
        if not stream_on(stream) or entry.get("unlooked"):
            return False  # nobody looked: silence is not evidence
        ok_held = True
    else:
        return False
    product = product_of(entry)
    obj = {"v": 1, "fp": fp, "release": rec["fixed_in"], "installed_at": iso(installed),
           "held_days": HELD_DAYS, "held": ok_held}
    text = (f"Held: not seen in the {HELD_DAYS} days since this house installed "
            f"{product} {running or rec['fixed_in']} (fixed in {rec['fixed_in']})."
            if ok_held else
            f"Came back within {HELD_DAYS} days of installing {product} "
            f"{rec['fixed_in']}: seen again {_date(entry.get('last_seen'))}.")
    ok, err = github.comment(token, repo, int(entry.get("issue") or 0),
                             text + "\n\n" + blocks.make_block("held", obj))
    if not ok:
        entry["error"] = err
        return False
    rec.update(posted=True, held=ok_held, posted_at=now, at=now)
    if not ok_held:
        entry["came_back_at"] = float(entry.get("last_seen") or now)
    entry.pop("error", None)
    return True


def _held_dropped(token: str, repo: str, now: float, verdicts: dict,
                  was_said: dict) -> int:
    """`_held_check` for the fixed reports the list has dropped: gone quiet
    long before the cloud got to them, and seen again they would be back on
    the list (`_restore`). A close from more than a month ago starts no
    seven days now: that install is history, and nobody reads the answer."""
    with _LOCK:
        data = _load()
    posted = 0
    for fp, entry in all_reports(data).items():
        if posted >= HELD_PER_PASS:
            break
        if fp in data["items"] or (fp not in verdicts["held"] and now - float(
                entry.get("closed_at") or 0) > 30 * 86400):
            continue
        was = copy.deepcopy(entry)
        _held_check(token, repo, entry, now, running_for(
            entry, str(data.get("version") or ""), data.get("products")), verdicts)
        if entry != was or (verdicts["held"].get(fp) or {}).get("posted_at") == now:
            posted += 1
            _keep([(was, entry)], (was_said, verdicts))
    _keep([], (was_said, verdicts))
    return posted


def _post_canary_final(token: str, repo: str, entry: dict) -> bool:
    """A canary's verdict, said once as a comment the moment it is final:
    the cloud is told by a notification rather than having to re-read a
    body it already read an hour ago."""
    if not entry.get("canary_final") or entry.get("canary_final_posted"):
        return False

    obj = _aliased(lambda aliases: canary_object(
        entry, lambda text: aliases.apply(scrub(text))))
    signals = []
    if obj.get("start_crash"):
        signals.append("brAIn restarted repeatedly or failed to start")
    for key, words in (("new_faults", "new fault"), ("came_back", "fix that came back"),
                       ("scorecard_drops", "rule that got less right")):
        n = len(obj.get(key) or [])
        if n:
            signals.append(f"{n} {words}{'s' if n != 1 else ''}")
    text = (f"Canary verdict for {obj.get('product')} {obj.get('release')}: "
            f"**{obj.get('verdict')}**"
            + (f" ({'; '.join(signals)})." if signals else "."))
    ok, err = github.comment(token, repo, int(entry.get("issue") or 0),
                             text + "\n\n" + blocks.make_block("canary", obj))
    if not ok:
        entry["error"] = err
        return False
    entry["canary_final_posted"] = True
    entry.pop("error", None)
    return True


def efficacy(data: dict | None = None, v: dict | None = None) -> dict:
    """How well the loop's fixes hold on this house (plan 1.4), counted by
    code from what the house itself recorded — never a model's estimate.

    * ``held_7d``: of the fixes whose seven days are decided, how many
      stayed silent;
    * ``came_back``: of the fixes this house saw installed, how many were
      seen again afterwards (at any time);
    * ``awaiting_update``: fixed reports whose release is not installed;
    * ``canaries``: the newest releases' canary verdicts."""
    data = _load() if data is None else data
    v = _vload() if v is None else v
    items = all_reports(data)
    recs = [r for r in (v.get("held") or {}).values() if isinstance(r, dict)]
    decided = [r for r in recs if r.get("posted")]
    kept = sum(1 for r in decided if r.get("held"))
    back = 0
    for fp, r in (v.get("held") or {}).items():
        entry = items.get(fp) if isinstance(items.get(fp), dict) else {}
        if (r.get("posted") and not r.get("held")) or \
                float(entry.get("came_back_at") or 0) > float(r.get("installed_at") or 0):
            back += 1

    def rate(n: int, of: int):
        return round(100.0 * n / of, 1) if of else None
    try:
        from . import canary  # noqa: PLC0415 — canary reads this module
        canaries = canary.recent()
    except Exception as exc:  # noqa: BLE001 — a figure, not the loop
        log.info("devloop: could not read the canary verdicts: %s", exc)
        canaries = []
    waiting = awaiting_update(items, str(data.get("version") or ""),
                              data.get("products") or {})
    return {
        "held_7d": {"held": kept, "of": len(decided), "rate": rate(kept, len(decided))},
        "came_back": {"count": back, "of": len(recs), "rate": rate(back, len(recs))},
        "watching": len(recs) - len(decided),
        "awaiting_update": len(waiting),
        "canaries": canaries,
    }


def status() -> dict:
    data = _load()
    v = _vload()
    waiting = awaiting_update(all_reports(data), str(data.get("version") or ""),
                              data.get("products") or {})
    turned = data.get("refused") if isinstance(data.get("refused"), dict) else {}
    return {
        "usefulness": usefulness(v),
        # New reports turned away since the list filled up with ones that
        # wait to be sent (`FULL_WORDS`), or 0.
        "refused": int(turned.get("count") or 0),
        "slowed": v["slowed"],
        "verdicts_at": float(v.get("at") or 0),
        # The newest close the cloud made, so a cloud half that has
        # stopped answering is a date going stale rather than a silence.
        "cloud_last_seen": cloud_last_seen(v),
        # Fixed reports whose fix this house has not installed yet: how
        # many, and the oldest release they need.
        "awaiting_update": len(waiting),
        "awaiting_version": waiting[0]["fixed_in"] if waiting else "",
        "version": str(data.get("version") or ""),
        "last_run": data.get("last_run") or {},
        "runs_left": runs_left(),
        "last_sweep": STATE["last_sweep"] or data.get("swept_at") or 0,
        "last_send": STATE["last_send"],
        "error": STATE["error"],
        "running": STATE["running"],
        # A pass is sending now, so a report marked to send is not held.
        "sending": _SENDING.locked(),
        # Claude replies that could not be read, per stream: count, when the
        # last one was, and why (`note_unreadable`).
        "unreadable": data.get("unreadable") or {},
        # Streams that could not look on their last try (`note_blind`), and
        # the release Screens last photographed brAIn's own panel on.
        "blind": _blind(data),
        "photographed": data.get("photographed") or {},
        # Whether the fixes held, counted on this house (plan 1.4).
        "efficacy": efficacy(data, v),
    }
