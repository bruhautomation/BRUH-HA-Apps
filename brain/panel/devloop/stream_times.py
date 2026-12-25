"""When each stream is due, what it could not look at, and how many runs are left today.

Part of the queue (`upstream`), which holds the lock and the file: everything
here reads and writes them through it."""
from __future__ import annotations

import logging
import time

from textclip import said

from . import STREAMS, WALK_APPS, load_settings, stream_on, upstream

log = logging.getLogger("brain.devloop")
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
        "stopped": "brAIn was stopped before the pass was finished",
    },
}
BLIND_WHERE = {"screens": "Screens"}
BLIND_WHAT = {"screens": "could not photograph: {reason}"}
# What a pass that was cut short is filed as (`note_cut_short`), which the
# canary holds against no release.
CUT_SHORT_ROW = (BLIND_WHERE["screens"],
                 BLIND_WHAT["screens"].format(reason=BLIND_REASONS["screens"]["stopped"]))


def _day(now: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(now))


def due_streams(now: float | None = None) -> list[str]:
    """The streams whose schedule says a pass is owed now."""
    now = now or time.time()
    settings = load_settings()
    if not settings.get("enabled"):
        return []
    data = upstream._load()
    last = data.get("last_run") or {}
    slowed = upstream._vload()["slowed"]
    out = []
    for name in STREAMS:
        hours = upstream.effective_hours((settings.get("schedule") or {}).get(name) or 0,
                                name in slowed)
        if not hours or not (settings.get("streams") or {}).get(name):
            continue
        since = now - float(last.get(name) or 0)
        if since >= hours * 3600:
            out.append(name)
        elif (name == "screens" and since >= SCREENS_RELEASE_GAP_H * 3600
              and (unphotographed(data) or screens_left(data)
                   or (_blind(data).get(name) or {}).get("reason") == "stopped")):
            # A release nobody has looked at is owed now, not next week, and
            # so are the screens a pass ran out of time for and a pass that
            # was cut short. A schedule of "only when asked" is still only
            # when asked.
            out.append(name)
    return out


def unphotographed(data: dict | None = None) -> bool:
    """Whether the release this house runs has no Screens capture of
    brAIn's own panel yet. The release is the queue's `version`, stamped by
    every sweep; one that is not a version (a dev build, a queue never
    swept) is never "new", so it cannot drive a capture."""
    data = upstream._load() if data is None else data
    running = str(data.get("version") or "")
    if not upstream.version_tuple(running):
        return False
    shot = data.get("photographed") if isinstance(data.get("photographed"), dict) else {}
    return str(shot.get("version") or "") != running


def screens_left(data: dict | None = None) -> list[str]:
    """The capture targets (`screen_targets` keys) the last Screens pass
    did not finish, for the next pass to take first (#890)."""
    data = upstream._load() if data is None else data
    left = data.get("screens_left")
    return [str(k) for k in left if isinstance(k, str)] if isinstance(left, list) else []


def note_screens_left(keys) -> None:
    """Record what a Screens pass did not finish; an empty list clears it.
    While anything is left, the stream is owed another pass after
    `SCREENS_RELEASE_GAP_H` hours (`due_streams`). Never raises."""
    keys = [str(k)[:80] for k in keys or () if k][:100]
    try:
        with upstream._LOCK:
            data = upstream._load()
            if keys:
                data["screens_left"] = keys
            elif "screens_left" in data:
                data.pop("screens_left", None)
            else:
                return
            upstream._save(data)
    except Exception as exc:  # noqa: BLE001 — accounting must not fail a pass
        log.warning("devloop: could not record the screens left: %s", said(exc))


def sections_taken(data: dict | None = None) -> dict:
    """When each section of ⚙ was last photographed, by its screen's slug:
    a pass takes the ones it is longest since (`own_screens.for_pass`)."""
    data = upstream._load() if data is None else data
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
        with upstream._LOCK:
            data = upstream._load()
            there = {row[0] for row in own_screens.every()}
            taken = {s: at for s, at in sections_taken(data).items() if s in there}
            taken.update(dict.fromkeys(slugs, round(now or time.time())))
            data["sections_taken"] = taken
            upstream._save(data)
    except Exception as exc:  # noqa: BLE001 — accounting must not fail a pass
        log.warning("devloop: could not record the sections photographed: %s", said(exc))


def note_photographed(version: str, now: float | None = None) -> None:
    """Record that Screens photographed brAIn's own panel on ``version``,
    which is also the stream seeing again: `note_blind`'s record goes, and
    the Faults stream's row with it. Never raises."""
    try:
        with upstream._LOCK:
            data = upstream._load()
            data["photographed"] = {"version": str(version or "")[:40],
                                    "at": now or time.time()}
            if isinstance(data.get("blind"), dict):
                data["blind"].pop("screens", None)
            upstream._save(data)
    except Exception as exc:  # noqa: BLE001 — accounting must not fail a pass
        log.warning("devloop: could not record the screens capture: %s", exc)


def note_blind(stream: str, reason: str, why: str = "",
               now: float | None = None, *, explained: bool = False) -> None:
    """Record that a stream could not look, and why.

    A Screens pass that was skipped or failed used to answer only the press
    that asked for it: a scheduled one filed nothing and said nothing, so a
    month with no panel audit read, on the house and in the cloud, as a
    month with nothing to report. This record is what `blind_rows` hands
    the Faults stream and what ⚙ › Developer says under the stream
    (`blind_notes`). One record per stream: a new reason class replaces
    the old one, the same one counts up. One that is ``explained`` is no
    fault: it is said in ⚙ and not filed, and leaves a record that is.
    Never raises."""
    if reason not in BLIND_REASONS.get(stream, {}):
        return
    now = now or time.time()
    try:
        with upstream._LOCK:
            data = upstream._load()
            seen = data.setdefault("blind", {})
            row = seen.get(stream) if isinstance(seen.get(stream), dict) else {}
            same = row.get("reason") == reason
            if explained and same and not row.get("explained"):
                return
            seen[stream] = {
                "reason": reason, "why": str(why or "")[:200],
                "since": float(row.get("since") or now) if same else now,
                "at": now,
                "count": (int(row.get("count") or 0) if same else 0) + 1,
                "version": str(data.get("version") or "")[:40],
                **({"explained": True} if explained else {})}
            upstream._save(data)
    except Exception as exc:  # noqa: BLE001 — accounting must not fail a pass
        log.warning("devloop: could not record that %s could not look: %s",
                    stream, exc)


def _blind(data: dict | None = None) -> dict:
    data = upstream._load() if data is None else data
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
        if not stream_on(stream) or row.get("explained"):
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
                  f"{upstream._date(row.get('since'))}, the last on {upstream._date(row.get('at'))}"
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
            + (f" ({count} tries since {upstream._date(row.get('since'))})" if count > 1 else "")
            + ". Nothing was sent for it. It tries again within "
            + f"{SCREENS_RELEASE_GAP_H} hours"
            + ("." if row.get("explained") else
               ", and while the Faults stream is on it is reported there."))
    return out


# ---------------------------------------------------------------------------
# The Walkthrough's looks, one app at a time
# ---------------------------------------------------------------------------

def walk_state(data: dict | None = None) -> dict:
    """``{app: {"at", "version", "rows", "error"}}``: when each app was
    last looked at, on which of its versions, and what came of it."""
    data = upstream._load() if data is None else data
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
        with upstream._LOCK:
            data = upstream._load()
            seen = data.setdefault("walks", {})
            row = seen.get(app) if isinstance(seen.get(app), dict) else {}
            seen[app] = {"at": now or time.time(),
                         "version": str(row.get("version") or "")[:40] if error
                         else str(version or "")[:40],
                         "rows": 0 if error else max(0, int(rows or 0)),
                         "error": str(error or "")[:200]}
            upstream._save(data)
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
    used = upstream._load().get("runs") or {}
    count = int(used.get("count") or 0) if used.get("day") == _day(now) else 0
    return max(0, int(load_settings().get("max_runs_per_day") or 0) - count)


def spend_run(now: float | None = None) -> bool:
    """Take one Claude-run pass from today's cap, or say there is none."""
    now = now or time.time()
    with upstream._LOCK:
        if runs_left(now) <= 0:
            return False
        data = upstream._load()
        used = data.get("runs") or {}
        count = int(used.get("count") or 0) if used.get("day") == _day(now) else 0
        data["runs"] = {"day": _day(now), "count": count + 1}
        upstream._save(data)
    return True


def mark_run(stream: str, now: float | None = None) -> None:
    """Stamp a stream as run without filing anything (a pass that found
    nothing still ran, and must not be asked again until it is due)."""
    with upstream._LOCK:
        data = upstream._load()
        data.setdefault("last_run", {})[stream] = now or time.time()
        upstream._save(data)


def begin_pass(stream: str, now: float | None = None) -> None:
    """Stamp a long pass as run before it looks at anything, and mark it as
    begun, so one that brAIn is stopped in the middle of waits its turn like
    any other and is said (`note_cut_short`)."""
    now = now or time.time()
    with upstream._LOCK:
        data = upstream._load()
        data.setdefault("last_run", {})[stream] = now
        data.setdefault("begun", {})[stream] = now
        upstream._save(data)


def end_pass(stream: str) -> float:
    """The pass is over, however it went: take its mark away and answer when
    it began, 0 when there was none."""
    with upstream._LOCK:
        data = upstream._load()
        at = float((data.get("begun") or {}).pop(stream, 0))
        if at:
            upstream._save(data)
        return at


def note_cut_short(stream: str) -> None:
    """Say a pass that brAIn was stopped in the middle of. Asked when no pass
    is under way, before a round's first one: a mark still there is that
    pass's. Never raises."""
    from . import canary  # noqa: PLC0415 — it reads the queue back
    try:
        at = end_pass(stream)
        if at:
            note_blind(stream, "stopped", explained=canary.ending_explained(at))
    except Exception as exc:  # noqa: BLE001 — accounting must not fail a pass
        log.warning("devloop: could not say that %s was cut short: %s", stream, said(exc))
