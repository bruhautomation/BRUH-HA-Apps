"""The house's health after it installs a release: the canary.

With no person in the loop (the owner's decision, plan section 0), what
replaces the human who would have noticed a bad release is the house that
installed it. For a window after every install (`canary_window_hours`,
24) the `canary` stream reports, once an hour, in ONE rolling issue per
release titled ``[canary] brain <version>``:

* ``new_faults`` — fault fingerprints first seen on this release (seen on
  at least two passes, so one blip while the add-on came back is not a
  fault the release made);
* ``came_back`` — fixed reports seen again after the install
  (`upstream._follow_up`'s and `_held_check`'s ``came_back_at``);
* ``scorecard_drops`` — a rule whose right-share fell by
  `DROP_POINTS` or more against the previous release, read off the settled
  ledger's ``release`` field (absent on a ledger from before that field:
  then there is nothing to compare, and nothing is claimed);
* ``start_crash`` — `UNREADY_STARTS` starts on this release never reached a
  running checks loop, or `CRASH_STARTS` ended without anybody stopping
  them (`start_crash`). A restart, an update and a machine that went down
  are neither.

Any one of them is ``regressed``, said at once; none by the window's end
is ``healthy``; until then ``pending``. The cloud reverts the release's
PR on a regression. The verdict is final once said: the stream files
nothing more for that release, and `upstream._post_canary_final` posts it
once as a comment. A release replaced before its window ended is judged on
what its window saw.

The other BRUH add-ons get the same, cheaply, from what the siblings stream
already reads: a new release of one (its version moving in the queue's
``products``) opens its own canary, judged on that add-on's new faults, its
fixes that came back and its "not running although set to start" row.
There is no scorecard for them.

Pure where it can be (`judge`, `rows_for`); the state is `canary.json`
beside the queue, and `canary-stop.json` the last stop, which the next start
reads into it. Never raises out of `pass_rows`: it runs on the tick.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import zlib
from pathlib import Path

import atomic_write

from . import data_dir, enabled, load_settings
from .siblings import PRODUCTS, spec_by_name

log = logging.getLogger("brain.devloop")

DROP_POINTS = 20.0
# A rule needs this many endings on BOTH releases before its share is
# compared: two Wrongs out of two is not a release getting worse.
MIN_ENDINGS = 3
CRASH_STARTS = 4
UNREADY_STARTS = 2
# A start that was stopped without reaching the checks loop never came up only
# when it had been given the time to; one stopped sooner is a person pressing
# Restart twice. A finished start-up reaches the loop two minutes later, so
# `COMES_UP_S` is long past it. One stopped during its start-up after
# `STARTS_UP_S` hung or was only slow (the Supervisor's watchdog restarts an
# app after two to four minutes without an answer), and which of the two is
# told by whether a later start of the release came up.
STARTS_UP_S = 100
COMES_UP_S = 15 * 60
# The longest a stop waits for its note: the Supervisor gives an app seconds.
STOP_WAIT_S = 1.0
# And the checks loop for the file, which it asks for again next round.
READY_WAIT_S = 1.0
# What the panel calls itself while the Supervisor does not say its version.
NO_VERSION = ("", "?", "dev")
BOOT_ID = Path("/proc/sys/kernel/random/boot_id")
# What the Supervisor wrote when it started brAIn: the options it runs on.
OPTIONS_FILE = Path(os.environ.get("BRAIN_ADDON_OPTIONS_FILE", "/data/options.json"))
# Room for a day of a release that starts every ten minutes (`started`).
MAX_STARTS = 200
DAY_S = 86400
MAX_RELEASES = 12
RECENT = 5
NEW_FAULT_MIN_SEEN = 2
BRAIN = "brAIn"
# A canary waits for nobody's press, and the fault it counts may: the words
# of a report still waiting for Send stay in the house until it is pressed.
HELD_WHAT = "a fault whose own report is still waiting for Send on this house"


def state_file():
    return data_dir() / "canary.json"


def stop_file():
    return data_dir() / "canary-stop.json"


def load() -> dict:
    try:
        data = json.loads(state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    if not isinstance(data.get("products"), dict):
        data["products"] = {}
    if not isinstance(data.get("starts"), list):
        data["starts"] = []
    return data


def save(data: dict) -> None:
    data["starts"] = [s for s in data.get("starts") or [] if isinstance(s, dict)][-MAX_STARTS:]
    for prod in (data.get("products") or {}).values():
        rel = prod.get("releases") or {}
        if len(rel) > MAX_RELEASES:
            for ver in sorted(rel, key=lambda k: float(rel[k].get("installed_at") or 0)
                              )[:len(rel) - MAX_RELEASES]:
                rel.pop(ver, None)
    atomic_write.write_json(state_file(), data, mode=0o600)


def slug(product: str) -> str:
    spec = spec_by_name(product)
    return str(spec["key"]) if spec else "brain"


# ---------------------------------------------------------------------------
# The heartbeat: every start, and whether it reached a running loop
# ---------------------------------------------------------------------------

# One writer of `canary.json` at a time: a start, its being ready and the
# hourly pass each read it, change it and write it back.
_LOCK = threading.Lock()
# The start THIS process noted: its row's `at`, the monotonic clock then (a
# house's clock may jump while it starts), and what has been written about it.
_MINE: dict = {}


def _boot() -> str:
    """Which boot of the machine this is, or "" when it does not say."""
    try:
        return BOOT_ID.read_text(encoding="ascii").strip()[:40]
    except (OSError, ValueError):
        return ""


def _options() -> int | None:
    """A checksum of the options brAIn runs on, which says that they changed
    and nothing of what they are, or None when they cannot be read."""
    try:
        kept = json.loads(OPTIONS_FILE.read_text(encoding="utf-8"))
        return zlib.crc32(json.dumps(kept, sort_keys=True).encode("utf-8"))
    except (OSError, ValueError):
        return None


def note_start(version: str, now: float | None = None) -> None:
    """The panel started on ``version``. Called from `on_startup`; recorded
    only while the loop is on, and never raises."""
    try:
        _MINE.clear()
        if not enabled():
            return
        at = float(now or time.time())
        with _LOCK:
            # Before the write, so a stop that comes during it is noted too.
            _MINE.update(at=at, began=time.monotonic())
            data = load()
            _read_stop(data)
            data["starts"].append({
                "at": at, "version": str(version or "")[:40], "ready": False,
                # Filled in by the start after it (`_read_stop`). None on a
                # start that is over is one nobody stopped; no such key is a
                # start an older release noted, which says nothing.
                "stopped_after_s": None, "starting": False, "boot": _boot(),
                "options": _options()})
            save(data)
    except Exception as exc:  # noqa: BLE001 — a start must not fail on this
        log.info("devloop canary: could not note the start: %s", exc)


def _read_stop(data: dict) -> None:
    """Put the stop the last process left (`note_stop`) on the start it ended."""
    try:
        note = json.loads(stop_file().read_text(encoding="utf-8"))
        at, ran = note["at"], float(note["stopped_after_s"])
    except (OSError, ValueError, KeyError, TypeError):
        return
    for row in data["starts"]:
        if isinstance(row, dict) and row.get("at") == at:
            row.update(stopped_after_s=ran, starting=bool(note.get("starting")))


def note_ready(now: float | None = None) -> None:
    """This start reached the checks loop: it came up. Asked on every round
    of the loop, so one failed write is not a start that never came up.
    Never raises and never waits long for the file."""
    try:
        if not _MINE or _MINE.get("ready") or not _LOCK.acquire(timeout=READY_WAIT_S):
            return
        try:
            data = load()
            for row in reversed(data["starts"]):
                if isinstance(row, dict) and row.get("at") == _MINE["at"]:
                    row.update(ready=True, ready_at=float(now or time.time()))
                    save(data)
                    break
            _MINE["ready"] = True
        finally:
            _LOCK.release()
    except Exception as exc:  # noqa: BLE001 — the checks loop must go on
        log.info("devloop canary: could not note that the start came up: %s", exc)


def note_stop(starting: bool = False) -> None:
    """Somebody asked the panel to stop: a restart, an update, the machine
    going down. A crash never gets here, which is how the two are told
    apart. ``starting`` says its start-up had not finished, or had failed.

    One small file of its own, which waits for no lock and no disk: a note
    lost to a slow card would make a restart read as a crash, and the page
    cache outlives the process (after a power cut the next start is on
    another boot, which says enough). On a thread, not waited for past
    `STOP_WAIT_S`, so nothing can hold the stop up. Never raises."""
    try:
        if not _MINE or _MINE.get("stopped"):
            return
        _MINE["stopped"] = True
        ran = max(0.0, round(time.monotonic() - _MINE["began"], 1))
        note = {"at": _MINE["at"], "stopped_after_s": ran, "starting": bool(starting)}
        writer = threading.Thread(target=_write_stop, name="canary-stop", daemon=True,
                                  args=(json.dumps(note),))
        writer.start()
        writer.join(STOP_WAIT_S)
    except Exception as exc:  # noqa: BLE001 — a stop must not fail on this
        log.info("devloop canary: could not note the stop: %s", exc)


def _write_stop(note: str) -> None:
    try:
        atomic_write.write_text(stop_file(), note, mode=0o600, durable=False)
    except Exception as exc:  # noqa: BLE001 — see `note_stop`
        log.info("devloop canary: could not note the stop: %s", exc)


def _run_of(rows: list[dict], version: str) -> list[int]:
    """Where the newest unbroken run of starts on ``version`` is in
    ``rows``, newest first. A start that could not say its version is part
    of nobody's run and ends nobody's."""
    out: list[int] = []
    for i in range(len(rows) - 1, -1, -1):
        ran = str(rows[i].get("version") or "")
        if ran == version:
            out.append(i)
        elif out and ran not in NO_VERSION:
            break
    return out


def start_crash(starts: list[dict], version: str, until: float) -> bool:
    """Whether the panel struggled to stay up on ``version``: starts that
    never reached the checks loop, or starts that ended with nobody
    stopping them. Read over the release's whole run, because the first
    pass that sees a release is an hour's work after the starts that failed.
    A start stopped while it was still starting is held against the release
    only when no later start of it came up: a person pressing Restart on a
    slow start looks the same, until the release comes up.

    Left out, as saying nothing either way: the newest start of all (it is
    the one running), a start an older release noted, and one the machine
    went down under (the next start is on another boot)."""
    rows = [s for s in starts or [] if isinstance(s, dict)]
    died = never_up = 0
    ready = False
    for i in _run_of(rows, version):
        row, came_up = rows[i], ready
        ready = ready or bool(row.get("ready"))
        if (i == len(rows) - 1 or "stopped_after_s" not in row
                or float(row.get("at") or 0) >= until):
            continue
        boot, after = str(row.get("boot") or ""), str(rows[i + 1].get("boot") or "")
        if boot and after and boot != after:
            continue
        stopped = row["stopped_after_s"]
        died += stopped is None
        given = STARTS_UP_S if row.get("starting") and not came_up else COMES_UP_S
        if not row.get("ready") and (stopped is None or stopped > given):
            never_up += 1
    return died >= CRASH_STARTS or never_up >= UNREADY_STARTS


def _explained(before: dict, after: dict) -> bool:
    """Whether what is known explains why ``after`` started: an update, the
    machine going down, or options somebody changed. A person pressing
    Restart leaves no such mark, so one start that nothing explains says
    little and only a run of them does."""
    known = [(before.get(k), after.get(k)) for k in ("boot", "options")]
    was, now = str(before.get("version") or ""), str(after.get("version") or "")
    return (was != now and not {was, now} & set(NO_VERSION)) or any(
        a and b and a != b for a, b in known)


def started(now: float | None = None) -> dict:
    """How often brAIn started in the last day, by release, and how many of
    those starts were asked to stop: for the Diagnostics file. ``again`` is
    how many of them started the release this house runs once more with
    nothing to explain it, which `reports.faults` judges. Kept only while
    the loop is on, as the starts themselves are."""
    if not enabled():
        return {"recorded": False}
    since = float(now or time.time()) - DAY_S
    rows = [s for s in load()["starts"] if isinstance(s, dict)]
    by: dict[str, dict] = {}
    for row in rows:
        if float(row.get("at") or 0) > since:
            one = by.setdefault(str(row.get("version") or "?"),
                                {"starts": 0, "asked_to_stop": 0})
            one["starts"] += 1
            one["asked_to_stop"] += row.get("stopped_after_s") is not None
    runs = next((v for s in reversed(rows)
                 if (v := str(s.get("version") or "")) not in NO_VERSION), "")
    run = [rows[i] for i in _run_of(rows, runs)] if runs else []
    again = [row for row, before in zip(run, run[1:])
             if float(row.get("at") or 0) > since and not _explained(before, row)]
    return {"recorded": True, "last_24h": sum(v["starts"] for v in by.values()),
            "asked_to_stop": sum(v["asked_to_stop"] for v in by.values()),
            "by_release": by, "release": runs, "again": len(again),
            "last_again_at": float(again[0]["at"]) if again else 0}


def ending_explained(at: float) -> bool:
    """Whether what is known explains why the start that ran at ``at``
    ended. False when nothing says."""
    rows = [s for s in load()["starts"] if isinstance(s, dict)]
    return any(float(a.get("at") or 0) <= at < float(b.get("at") or 0) and _explained(a, b)
               for a, b in zip(rows, rows[1:]))


# ---------------------------------------------------------------------------
# Installs: a version that moved is a release installed
# ---------------------------------------------------------------------------

def observe(data: dict, versions: dict[str, str], now: float) -> list[tuple[str, str]]:
    """Record every product whose running version changed. A first
    reading is only the baseline, brAIn's included: the loop may have been
    switched on a year after the install, and every fault already there
    would read as one the release made. Answers ``[(product, version)]``
    newly installed."""
    out = []
    for product, version in versions.items():
        version = str(version or "")
        if version in NO_VERSION:
            continue
        prod = data["products"].setdefault(product, {"current": "", "releases": {}})
        prod.setdefault("releases", {})
        current = str(prod.get("current") or "")
        if current and product == BRAIN:
            _never_seen(data, prod, (current, version), now)
        if current == version:
            continue
        if current:
            old = prod["releases"].get(current)
            if isinstance(old, dict) and not old.get("superseded_at"):
                old["superseded_at"] = now
            prod["releases"][version] = {"installed_at": now, "previous": current,
                                         "verdict": "pending", "final": False}
            out.append((product, version))
        prod["current"] = version
    return out


def _never_seen(data: dict, prod: dict, seen: tuple, now: float) -> None:
    """The releases that started since the last pass and did not stay up
    long enough for one of their own: recorded here, by the release that
    came after them or the one put back, so their verdict is said at all.
    Only one that struggled to start is recorded; one that somebody passed
    over is not."""
    since, prod["looked_at"] = float(prod.get("looked_at") or 0), now
    for row in [s for s in data["starts"] if isinstance(s, dict)]:
        missed, at = str(row.get("version") or ""), float(row.get("at") or 0)
        if at <= since or missed in (*seen, *NO_VERSION, *prod["releases"]):
            continue
        if start_crash(data["starts"], missed, now):
            prod["releases"][missed] = {
                "installed_at": at, "previous": seen[0],
                "superseded_at": now, "verdict": "pending", "final": False}


# ---------------------------------------------------------------------------
# The judgement
# ---------------------------------------------------------------------------

def _mine(entry: dict, product: str) -> bool:
    named = str(entry.get("product") or "")
    named = named if named in PRODUCTS else BRAIN
    return named == product


def _held_against(entry: dict, product: str) -> bool:
    """Whether a report says anything about a release of ``product``. That a
    pass of pictures was cut short does not: one press of Restart does it,
    and a release that keeps stopping is told by its starts."""
    from . import upstream  # noqa: PLC0415 — upstream reads this module back
    return (_mine(entry, product)
            and (entry.get("where"), entry.get("what")) != upstream.CUT_SHORT_ROW)


def new_faults(items: dict, product: str, since: float, until: float) -> list[dict]:
    streams = ("faults", "morph") if product == BRAIN else ("siblings",)
    out = []
    for entry in (items or {}).values():
        if (not isinstance(entry, dict) or entry.get("stream") not in streams
                or not _held_against(entry, product) or entry.get("state") == "discarded"
                or entry.get("verdict") in ("not_brain", "duplicate", "declined")
                or int(entry.get("seen") or 0) < NEW_FAULT_MIN_SEEN):
            continue
        if since <= float(entry.get("first_seen") or 0) < until:
            held = entry.get("state") == "pending"
            out.append({"fp": str(entry.get("fp") or ""),
                        "what": HELD_WHAT if held else str(entry.get("what") or "")[:200]})
    out.sort(key=lambda r: r["fp"])
    return out[:20]


def came_back(items: dict, product: str, since: float, until: float) -> list[str]:
    out = []
    for entry in (items or {}).values():
        if not isinstance(entry, dict) or not _held_against(entry, product):
            continue
        at = float(entry.get("came_back_at") or 0)
        if not at and entry.get("verdict") == "fixed" and entry.get("returned"):
            at = float(entry.get("returned_at") or 0)
        if since <= at < until:
            out.append(str(entry.get("fp") or ""))
    return sorted(set(out))[:20]


def _shares(settled: list[dict], release: str) -> dict[str, tuple[int, int]]:
    """Per producer on one release: (confirmed, total), from the settled
    ledger rows that carry ``release`` — the scorecard's own counting
    (`findings_store.scorecard`): fixed/accepted right, ignored wrong."""
    out: dict[str, list[int]] = {}
    for e in settled or []:
        if not isinstance(e, dict) or str(e.get("release") or "") != release:
            continue
        src = str(e.get("source") or "")
        kind = e.get("kind")
        if not src or kind == "not_applicable":
            continue
        row = out.setdefault(src, [0, 0])
        if kind in ("fixed", "accepted"):
            row[0] += 1
            row[1] += 1
        elif kind == "ignored":
            row[1] += 1
    return {k: (v[0], v[1]) for k, v in out.items()}


def scorecard_drops(settled: list[dict], release: str, previous: str) -> list[dict]:
    """Producers whose right-share fell `DROP_POINTS` or more against the
    previous release. Nothing without a ``release`` on the ledger rows:
    "could not compare" is never "it dropped"."""
    if not release or not previous:
        return []
    now_s, was_s = _shares(settled, release), _shares(settled, previous)
    out = []
    for src, (right, total) in now_s.items():
        was = was_s.get(src)
        if not was or total < MIN_ENDINGS or was[1] < MIN_ENDINGS:
            continue
        before = round(100.0 * was[0] / was[1], 1)
        after = round(100.0 * right / total, 1)
        if before - after >= DROP_POINTS:
            out.append({"producer": src, "before": before, "after": after})
    out.sort(key=lambda r: (r["after"] - r["before"], r["producer"]))
    return out[:20]


def _sibling_crash(items: dict, product: str, since: float, until: float) -> bool:
    for entry in (items or {}).values():
        if (isinstance(entry, dict) and entry.get("stream") == "siblings"
                and _mine(entry, product)
                and str(entry.get("where") or "").endswith("· Add-on")
                and since <= float(entry.get("last_seen") or 0) < until):
            return True
    return False


def judge(rel: dict, *, product: str, version: str, items: dict, settled: list,
          starts: list, window_s: float, now: float) -> dict:
    """The block's object (without its digest) for one release, now."""
    since = float(rel.get("installed_at") or now)
    end = since + window_s
    until = min(end, float(rel.get("superseded_at") or end), now + 1)
    obj = {
        "v": 1,
        "product": slug(product),
        "release": version,
        "installed_at": _iso(since),
        "checked_at": _iso(now),
        "window_hours": int(round(window_s / 3600)),
        "new_faults": new_faults(items, product, since, until),
        "came_back": came_back(items, product, since, until),
        "scorecard_drops": (scorecard_drops(settled, version, str(rel.get("previous") or ""))
                            if product == BRAIN else []),
        "start_crash": (start_crash(starts, version, until) if product == BRAIN
                        else _sibling_crash(items, product, since, until)),
    }
    signal = bool(obj["new_faults"] or obj["came_back"] or obj["scorecard_drops"]
                  or obj["start_crash"])
    over = now >= end or bool(rel.get("superseded_at"))
    obj["verdict"] = "regressed" if signal else ("healthy" if over else "pending")
    return obj


def _iso(epoch: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(epoch or 0)))


def _sentence(obj: dict, product: str) -> str:
    """The human half: what was measured, in one paragraph."""
    parts = [f"{product} {obj['release']} was installed {obj['installed_at']}; "
             f"checked {obj['checked_at']}, in a {obj['window_hours']}-hour window."]
    if obj["verdict"] == "pending":
        parts.append("Nothing has gone wrong yet; the verdict is posted when the window ends.")
    elif obj["verdict"] == "healthy":
        parts.append("Healthy: no new faults, no fix came back, no rule got less "
                     "right and it started cleanly.")
    else:
        parts.append("Regressed:")
    lines = [" ".join(parts)]
    if obj["start_crash"]:
        lines.append(f"- {product} did not finish starting, or kept stopping by itself.")
    for f in obj["new_faults"]:
        lines.append(f"- New fault: {f['what']}")
    for fp in obj["came_back"]:
        lines.append(f"- A fixed report came back: `{fp}`")
    for d in obj["scorecard_drops"]:
        lines.append(f"- `{d['producer']}` was right {d['after']}% of the time, "
                     f"down from {d['before']}% on the release before.")
    return "\n".join(lines)


def rows_for(data: dict, *, items: dict, settled: list, window_s: float,
             now: float) -> list[dict]:
    """One row per release still being watched, its final verdict included
    on the pass it is reached — after which the release files nothing
    more. Marks what it finalised in ``data``."""
    out = []
    for product, prod in (data.get("products") or {}).items():
        for version, rel in (prod.get("releases") or {}).items():
            if not isinstance(rel, dict) or rel.get("final"):
                continue
            obj = judge(rel, product=product, version=version, items=items,
                        settled=settled, starts=data.get("starts") or [],
                        window_s=window_s, now=now)
            final = obj["verdict"] != "pending"
            rel["verdict"] = obj["verdict"]
            rel["checked_at"] = now
            if final:
                rel["final"] = True
                rel["final_at"] = now
            row = {"key": f"canary:{slug(product)}:{version}", "where": "canary",
                   "what": f"{slug(product)} {version}", "detail": "",
                   "body": _sentence(obj, product), "canary": obj, "final": final}
            if product in PRODUCTS:
                row.update(product=product, product_version=version)
            out.append(row)
    return out


def pass_rows(version: str, settled: list | None = None,
              now: float | None = None) -> list[dict]:
    """The canary stream's pass: read the installs off the queue's
    versions, and answer the rows. Never raises."""
    from . import upstream  # noqa: PLC0415 — upstream reads this module back
    now = now or time.time()
    try:
        queue = upstream._load()
        versions = {BRAIN: str(version or queue.get("version") or "")}
        for name, ver in (queue.get("products") or {}).items():
            if name in PRODUCTS:
                versions[name] = str(ver or "")
        settings = load_settings()
        try:
            hours = int(settings.get("canary_window_hours") or 24)
        except (TypeError, ValueError):
            hours = 24
        with _LOCK:
            data = load()
            observe(data, versions, now)
            rows = rows_for(data, items=queue.get("items") or {}, settled=settled or [],
                            window_s=max(1, hours) * 3600.0, now=now)
            save(data)
        return rows
    except Exception as exc:  # noqa: BLE001 — the tick must go on
        log.warning("devloop canary pass failed: %s", exc)
        return []


def recent(limit: int = RECENT) -> list[dict]:
    """The newest releases' verdicts, newest first: what ⚙ shows."""
    data = load()
    out = []
    for product, prod in (data.get("products") or {}).items():
        for version, rel in (prod.get("releases") or {}).items():
            if isinstance(rel, dict):
                out.append({"product": product, "release": version,
                            "verdict": str(rel.get("verdict") or "pending"),
                            "final": bool(rel.get("final")),
                            "installed_at": float(rel.get("installed_at") or 0)})
    out.sort(key=lambda r: -r["installed_at"])
    return out[:limit]
