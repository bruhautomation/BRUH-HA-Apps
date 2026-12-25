"""Checks on the machine Home Assistant is running on.

These are the failures that take a house down without anything in it
looking wrong: nothing has been backed up, an add-on that is meant to run
is not running, the disk is nearly full, the recorder database has grown
past what the disk can hold a copy of, and an integration that never
finished setting itself up. Every one of them is quiet right up until it
is not recoverable. An app that will not let go of the processor is read off
BRUH Task Manager's sensor, on a house that has it.

They read the Supervisor's own answers (``/backups``, ``/addons``,
``/host/info``), one ``stat`` of the recorder
database, brAIn's own measurement of its folder, the month's look at the
statistics nothing uses, and Core's own list of config entries. A source
that did not answer leaves its key unavailable, so the checks that need it
do not run, and so cannot clear a row they could not look at.

``ADDON_STOPPED_TEXT`` is exported because ``panel/healing.py`` has to
tell this check's two rows apart, and a finding's text is the only stable
id it has — the store dedupes on it. Comparing against the constant the
check itself writes is an identity test; matching a pattern against the
prose would be a guess that goes wrong the first time the sentence is
reworded.
"""
from __future__ import annotations

import re

import data_upkeep
import numfmt
import old_statistics

from ._util import (CouldNotLook, House, age_days, evidence_for, history_cut,
                    join_names, num, parse_ts, when)

GB = 1024.0 ** 3
BACKUP_STALE_DAYS = 7
# Free space below either of these is worth saying out loud: a percentage
# alone is meaningless on a 32GB SD card and an absolute alone is
# meaningless on a 2TB NVMe.
DISK_FREE_MIN_GB = 2.0
DISK_FREE_MIN_PCT = 8.0
# A recorder database this big is worth a look whatever the disk says.
DB_LARGE_GB = 1.0
# Home Assistant's own default when `recorder:` does not set one.
DEFAULT_PURGE_DAYS = 10

# The two rows `addon_down` can file, named so nothing has to match a
# pattern against them. See the module docstring.
ADDON_ERROR_TEXT = "An add-on is in an error state"
ADDON_STOPPED_TEXT = "An add-on set to start on boot is not running"


# One row per add-on since #1688, so an answer about one ("Leave stopped")
# is an answer about that one: the store keys an answer by the text, and a
# row naming every stopped add-on was answered for all of them at once.
# The same text whichever check files it (`addon.needed_stopped` too), so
# one answer silences the add-on and the integration that needs it.
def addon_stopped_text(name: str) -> str:
    return f"The {name} add-on is stopped"


def addon_crashed_text(name: str) -> str:
    return f"The {name} add-on crashed"


def addon_texts(addon: dict) -> tuple[str, str]:
    """Both of an add-on's row texts, for a reader matching a row to the
    add-on it is about (identity, never a pattern)."""
    name = str(addon.get("name") or addon.get("slug") or "an add-on")
    return addon_stopped_text(name), addon_crashed_text(name)


def addon_stop_said(addon: dict) -> str:
    """Who stopped it, from the Supervisor's own fields: an `error` state is
    an exit the Supervisor did not ask for (a crash); a clean `stopped`
    with boot automatic is somebody (or something) stopping it, since a
    crash would read `error`; boot manual is a person's setting."""
    state = str(addon.get("state") or "")
    boot = str(addon.get("boot") or "")
    if state == "error":
        return ("It crashed: the Supervisor reports it exited with an error "
                "rather than being stopped.")
    if boot == "manual":
        return ("It was stopped on purpose: it is set to start only by hand, "
                "and nothing has started it.")
    return ("It was stopped, not crashed: the Supervisor reports a clean stop "
            "with no error, so a person or an update stopped it, and it is "
            "set to start with Home Assistant.")

# A config entry in one of these never finished loading, so everything it
# provides is missing from the house. `setup_retry` is included on
# purpose: Home Assistant is retrying it on a backoff, and a retry that
# has been going since Tuesday is exactly as broken as an outright error
# — the difference is only whether Core has given up saying so.
# `migration_error` is deliberately NOT here: it is a different fix (a
# restore or a downgrade), and a reload cannot touch it.
ENTRY_FAILED_STATES = ("setup_error", "setup_retry")
ENTRY_FAILED_TEXT = "An integration did not finish setting up"
# What a card shows over that key: the thing, not the word for it.
ENTRY_FAILED_SHOWN = "Something Home Assistant connects to did not finish setting up"
# How long an entry has to have been failing before it is a finding. Core
# retries a `setup_retry` on a backoff and most come back on their own —
# a hub rebooting, a cloud service down for an hour, the network slower
# than Home Assistant after a power cut. A day is no longer that.
ENTRY_STUCK_S = 86400

HISTORY_INCOMPLETE_TEXT = "Home Assistant's history is incomplete"
HISTORY_NAMED = 3


def _sup(snap: dict) -> dict:
    return snap.get("supervisor") or {}


# ---------------------------------------------------------------------------
# sys.backup_stale — nothing has been backed up
# ---------------------------------------------------------------------------

def ha_backup_stamps(snap: dict) -> list[tuple[float, str]]:
    """When Home Assistant's own backup manager last made a backup, off its
    sensors (`backup` integration: "Last successful automatic backup").

    The Supervisor's list holds the backups stored on this machine and its
    network mounts; a house that backs up to Home Assistant Cloud, Google
    Drive or another location and keeps no copy here has a recent backup
    that list never shows. Read off the registry's platform and the
    sensor's own key, never a guessed entity id alone."""
    states = snap.get("states") or {}
    out = []
    candidates = {str(r.get("entity_id")) for r in snap.get("entities") or ()
                  if isinstance(r, dict) and r.get("platform") == "backup"
                  and "last_successful" in (str(r.get("unique_id") or "")
                                             + str(r.get("translation_key") or "")
                                             + str(r.get("entity_id") or ""))}
    candidates.add("sensor.backup_last_successful_automatic_backup")
    for eid in sorted(candidates):
        st = states.get(eid) or {}
        ts = parse_ts(st.get("state"))
        if ts is not None:
            out.append((ts, eid))
    return out


def _holds_home(backup: dict) -> bool:
    """Whether a backup holds Home Assistant itself. The one an add-on's
    update makes first holds that add-on and nothing else, and a house that
    updates every few days always has a fresh one of those. A Supervisor
    that does not say what a backup holds is believed."""
    content = backup.get("content")
    if backup.get("type") == "full" or not isinstance(content, dict):
        return True
    return bool(content.get("homeassistant", True))


def backup_stale(snap: dict, now: float) -> list[dict]:
    backups = _sup(snap).get("backups") or []
    ages = []
    partial = 0
    for b in backups:
        if not isinstance(b, dict):
            continue
        if not _holds_home(b):
            partial += 1
            continue
        age = age_days(b.get("date"), now)
        if age is not None:
            ages.append((age, b))
    # Home Assistant's own record of its last backup, wherever it was kept.
    managed = sorted((max(0.0, (now - ts) / 86400.0), eid)
                     for ts, eid in ha_backup_stamps(snap))
    if not ages and not managed:
        return [{
            "text": "Home Assistant has never been backed up",
            "detail": (("The backups on this machine hold only add-ons or "
                        "folders, not Home Assistant itself"
                        if partial else
                        "The Supervisor is holding no backups at all")
                       + ", and Home "
                       "Assistant records no automatic backup. A corrupt SD "
                       "card or a bad update takes the whole house with it."),
            "fix": "Settings > System > Backups > Create backup, then set "
                   "an automatic backup so it keeps happening.",
            "severity": "serious",
            "fixable": False,
            "entity_id": "",
        }]
    ages.sort(key=lambda r: r[0])
    newest_age = min([a for a, _ in ages] + [a for a, _ in managed])
    if newest_age < BACKUP_STALE_DAYS:
        return []
    if ages and ages[0][0] <= newest_age:
        _, newest = ages[0]
        said = (f"'{newest.get('name') or newest.get('slug') or 'a backup'}' "
                f"from {when(newest.get('date'))}, ")
    else:
        said = "Home Assistant's last automatic backup, "
    return [{
        "text": "The newest backup is more than a week old",
        "detail": f"{said}{int(newest_age)} days ago. "
                  f"{len(ages)} backup{'' if len(ages) == 1 else 's'} "
                  + ("of Home Assistant " if partial else "")
                  + "stored on this machine.",
        "fix": "Settings > System > Backups — take one now, and set an "
               "automatic backup so this does not drift again.",
        "severity": "warning",
        "fixable": False,
        "entity_id": "",
    }]


# ---------------------------------------------------------------------------
# sys.addon_down — set to start, and not running
# ---------------------------------------------------------------------------

def addon_down(snap: dict, now: float) -> list[dict]:
    """One row per add-on set to start that is not running: crashed (the
    Supervisor's `error`) or stopped cleanly, said which (#1688), with what
    it leaves with nothing to talk to. An add-on the household said to
    leave stopped answers through its row's own text (`addon_stopped_text`),
    which the integration's row shares."""
    from .audit import addon_dependents  # noqa: PLC0415

    addons = _sup(snap).get("addons") or []
    out = []
    for a in sorted((a for a in addons if isinstance(a, dict)),
                    key=lambda a: str(a.get("name") or a.get("slug") or "")):
        if not a.get("installed", True):
            continue
        name = str(a.get("name") or a.get("slug") or "an add-on")
        state = str(a.get("state") or "")
        needs = addon_dependents(snap, a)
        tail = (f" {needs} needs it and has nothing to talk to while it is "
                "down." if needs else "")
        if state == "error":
            out.append({
                "text": addon_crashed_text(name),
                "detail": addon_stop_said(a) + tail,
                "fix": f"Start {name} again; if it keeps crashing, its log "
                       "under Settings > Add-ons says why.",
                "severity": "serious",
                "fixable": False,
                "entity_id": "",
            })
        elif (state != "started" and str(a.get("boot") or "") == "auto"
              and str(a.get("startup") or "") != "once"):
            # `boot: manual` is somebody's decision, not a fault. An add-on
            # with no boot recorded is one whose info we could not read,
            # and "I could not look" is not "it is down". `startup: once` is
            # one made to run and stop: stopped is it having done its work.
            out.append({
                "text": addon_stopped_text(name),
                "detail": addon_stop_said(a) + tail,
                "fix": f"Start {name}, or leave it stopped if that was "
                       "meant.",
                "severity": "warning",
                "fixable": False,
                "entity_id": "",
            })
    return out


# ---------------------------------------------------------------------------
# sys.disk_space — the host is nearly full
# ---------------------------------------------------------------------------

def _floats(host: dict) -> tuple[float | None, float | None]:
    return num(host.get("disk_free")), num(host.get("disk_total"))


def disk_space(snap: dict, now: float) -> list[dict]:
    host = _sup(snap).get("host") or {}
    free, total = _floats(host)
    if free is None or total is None or total <= 0:
        return []
    pct = free / total * 100.0
    if free > DISK_FREE_MIN_GB and pct > DISK_FREE_MIN_PCT:
        return []
    return [{
        "text": "The disk Home Assistant runs on is nearly full",
        "detail": f"{free:.1f} GB free of {total:.1f} GB ({pct:.0f}%). "
                  "A full disk stops the recorder, stops backups, and can "
                  "corrupt the database it stops in the middle of.",
        "fix": "Delete old backups first — they are the biggest thing on "
               "most systems. Then have the recorder keep fewer days of "
               "history, or exclude the entities that write most often.",
        "severity": "serious",
        "fixable": False,
        "entity_id": "",
    }]


# ---------------------------------------------------------------------------
# sys.recorder_size — the database has outgrown its headroom
# ---------------------------------------------------------------------------

def recorder_size(snap: dict, now: float) -> list[dict]:
    rec = snap.get("recorder") or {}
    db_bytes = num(rec.get("db_bytes"))
    if not db_bytes:
        return []
    db_gb = db_bytes / GB
    keep = rec.get("purge_keep_days")
    keep_text = (f"purge_keep_days is {keep}" if isinstance(keep, int)
                 else f"purge_keep_days is not set, so it is Home "
                      f"Assistant's default of {DEFAULT_PURGE_DAYS} days")
    # The disk is opportunistic: this check needs the recorder key and
    # nothing else, so that a Supervisor outage cannot take it out. When
    # the host did answer, "no room for a copy" is the sharper sentence.
    free, _total = _floats(_sup(snap).get("host") or {})
    tight = free is not None and free < db_gb
    if db_gb < DB_LARGE_GB and not tight:
        return []
    detail = f"The database is {db_gb:.1f} GB. {keep_text}."
    if tight:
        detail += (f" There is {free:.1f} GB free — less than the database "
                   "itself, so a backup of it cannot be written.")
    return [{
        "text": "The recorder database has grown large",
        "detail": detail,
        "fix": "Have the recorder keep fewer days of history, or exclude "
               "the entities that write most often (a power meter at one "
               "row a second is most of a database like this). The file "
               "only shrinks after a repack: in Developer tools > Actions, "
               "run Recorder: Purge with repack on.",
        "severity": "warning" if tight else "info",
        "fixable": False,
        "entity_id": "",
    }]


# ---------------------------------------------------------------------------
# sys.brain_disk — brAIn's own folder has grown out of proportion
# ---------------------------------------------------------------------------

def brain_disk(snap: dict, now: float) -> list[dict]:
    """One row whichever floor was passed, so a folder that grows past the
    second while the first still holds is not a second problem."""
    disk = snap.get("brain_disk") or {}
    grew = num(disk.get("grown_by")) or 0
    largest = num(disk.get("largest_bytes")) or 0
    growing = grew > data_upkeep.GROWTH_BYTES
    if not growing and largest <= data_upkeep.BIG_FOLDER_BYTES:
        return []
    label = disk.get("grown" if growing else "largest") or ""
    size = numfmt.size(disk.get("grown_bytes") if growing else largest)
    total = numfmt.size(disk.get("total"))
    about = data_upkeep.about_folder(label)
    return [{
        "text": "brAIn's own files are taking a lot of space",
        # Which folder comes first: a brief and a first look read only the
        # start of this.
        "detail": (f"What grew is {about['name']}: {numfmt.size(grew)} more in "
                   f"a week, {size} now. {about['holds']} brAIn's own files "
                   f"take {total} in all." if growing else
                   f"The largest part is {about['name']}: {size} of the "
                   f"{total} brAIn's own files take. {about['holds']}"),
        "fix": about["step"],
        "technical": [f"/data/{label}: {size}"],
        "severity": "warning",
        "fixable": False,
        "entity_id": "",
    }]


# ---------------------------------------------------------------------------
# sys.regular_jobs — something brAIn does on a schedule has stopped coming
# ---------------------------------------------------------------------------

def regular_jobs(snap: dict, now: float) -> list[dict]:
    """One row per job past its limit (`on_time.late`, which the health
    verdict reads too). It clears on the first pass after the job came."""
    return [{
        "text": job["text"], "detail": job["detail"], "fix": job["fix"],
        "technical": job["technical"],
        "severity": "info" if job["measured"] else "warning",
        "fixable": False,
        "entity_id": "",
    } for job in snap.get("on_time") or []]


# ---------------------------------------------------------------------------
# sys.entry_failed — an integration that never finished setting up
# ---------------------------------------------------------------------------

def failed_entries(snap: dict) -> list[dict]:
    """The config entries that did not load, oldest id first.

    Shared with ``panel/healing.py`` rather than recomputed there, for the
    reason ``dev.unavailable`` and ``dev.zwave_dead`` share
    ``_zwave_dead_devices``: two answers to "which integrations are
    broken" is one too many, and the healer would be acting on a set the
    finding is not about.

    A **disabled** entry is somebody's decision, and an **ignored** one is
    a discovery somebody waved off — neither is a fault, and reporting
    them is how this check would fire on a healthy house.
    """
    out = []
    for entry in snap.get("config_entries") or []:
        if not isinstance(entry, dict) or not entry.get("entry_id"):
            continue
        if entry.get("disabled_by") or entry.get("source") == "ignore":
            continue
        if str(entry.get("state") or "") not in ENTRY_FAILED_STATES:
            continue
        out.append(entry)
    return sorted(out, key=lambda e: str(e.get("entry_id")))


def stamp_failing(entries: list, ledger: dict | None, now: float) -> dict:
    """Write `failing_since` onto every failing entry; return the ledger.

    Core records when an entry was created and never when it stopped
    loading, so the collector keeps `{entry_id: first seen failing}` and
    hands it back here each pass. An entry the ledger already knows keeps
    its stamp; a new failure is stamped now. When there is no ledger yet
    (the first pass after an update) a failure brAIn was not there to see
    start is stamped with when the entry was created, or 0 — "longer than
    brAIn has been watching" — so a row already on the list is not cleared
    and filed again a day later. An entry that loads drops out.
    """
    first = ledger is None
    ledger = ledger or {}
    out: dict = {}
    for entry in entries or []:
        if not isinstance(entry, dict) or not entry.get("entry_id"):
            continue
        if str(entry.get("state") or "") not in ENTRY_FAILED_STATES:
            continue
        key = str(entry["entry_id"])
        if key in ledger:
            since = ledger[key]
        elif first:
            since = parse_ts(entry.get("created_at")) or 0
        else:
            since = now
        out[key] = since
        entry["failing_since"] = since
    return out


def stuck(entry: dict, now: float) -> bool:
    """Failing for at least `ENTRY_STUCK_S`. An entry with no stamp (a
    snapshot nothing stamped) is reported as it always was."""
    since = entry.get("failing_since")
    if since is None:
        return True
    since = num(since)
    return since is None or now - since >= ENTRY_STUCK_S


def entry_name(entry: dict) -> str:
    """An entry as a person knows it: its own title. The integration's
    domain is a slug (`homekit_controller`), so it is said only when there
    is no title, and then as words ("homekit controller")."""
    title = str(entry.get("title") or "").strip()
    if title:
        return title
    domain = str(entry.get("domain") or "").strip()
    return domain.replace("_", " ") if domain else "an integration"


_TAG = re.compile(r"<[^>]*>?")
_TITLE = re.compile(r"<title[^>]*>\s*([^<]*)", re.I)
_STATUS = re.compile(r"\b([1-5]\d\d)\b")
REASON_MAX = 160


def clean_reason(text: str) -> str:
    """An integration's error as a sentence: markup out, a page as its status.

    Integrations put whatever came back into the reason, and what came back
    is often a whole HTML error page cut off mid-tag. The words before the
    markup are the integration's own and are kept; the page itself becomes
    "HTTP 403" when its title carries a status, and "an HTML error page"
    when it does not — never the bytes.
    """
    text = str(text or "").strip()
    if "<" not in text:
        return " ".join(text.split())[:REASON_MAX]
    head, _, page = text.partition("<")
    page = "<" + page
    looks_like_page = bool(re.search(r"<\s*(!doctype|html|head|body|title)",
                                     page, re.I))
    if looks_like_page:
        title = _TITLE.search(page)
        status = _STATUS.search(title.group(1)) if title else None
        what = f"HTTP {status.group(1)}" if status else "an HTML error page"
        head = " ".join(head.split()).rstrip()
        return (f"{head} {what}" if head else what)[:REASON_MAX]
    return " ".join(_TAG.sub("", text).split())[:REASON_MAX]


# Why an entry did not load, read off the reason Core reports, as the
# sentence a person reads and the one action that fits it. Order is the
# order they are said in. The patterns are the words integrations put in
# `ConfigEntryNotReady`/`ConfigEntryAuthFailed`; a reason none of them
# matches is said in the integration's own words under "another reason".
ENTRY_REASONS = (
    ("auth", re.compile(r"auth|credential|password|token|unauthori[sz]ed|"
                        r"forbidden|\b40[13]\b|log ?in|sign.?in|api key|"
                        r"expired", re.I),
     "Sign-in rejected",
     "sign in again from its entry in Settings > Devices & services."),
    ("reach", re.compile(r"connect|timed? ?out|unreachable|no route|refused|"
                         r"host|network|resolve|dns|offline|not respond|"
                         r"no response|unavailable at|ssl|certificate", re.I),
     "Can't reach the device at its address",
     "check it is powered on and on the network at the address Home "
     + "Assistant has for it, then reload it in Settings > Devices & services."),
    ("server", re.compile(r"\b5\d\d\b|server error|service unavailable|"
                          r"bad gateway|rate limit|too many requests|\b429\b",
                          re.I),
     "The service it talks to answered with an error",
     "that is the service's side and Home Assistant keeps retrying it; "
     + "reload it if it has not loaded by tomorrow."),
    ("other", None, "Failed for another reason",
     "fix what its error names, then reload it in Settings > Devices & "
     + "services."),
    ("retry", None, "Still retrying, with no reason given",
     "Home Assistant keeps trying; turn on whatever it depends on if that "
     + "is off, or reload it in Settings > Devices & services."),
    ("silent", None, "Failed with no reason given",
     "reload it in Settings > Devices & services; if it fails again, "
     + "remove and add it again."),
)


def _and(names: list[str]) -> str:
    """"A", "A and B", "A, B and C" — past six, `join_names`' count."""
    if len(names) > 6:
        return join_names(names)
    return (", ".join(names[:-1]) + " and " + names[-1]
            if len(names) > 1 else (names[0] if names else ""))


def entry_reason(entry: dict) -> str:
    """The kind of failure an entry reports (`ENTRY_REASONS`' first field)."""
    reason = clean_reason(entry.get("reason") or "")
    if not reason:
        return "retry" if entry.get("state") == "setup_retry" else "silent"
    for kind, pattern, _said, _do in ENTRY_REASONS:
        if pattern is not None and pattern.search(reason):
            return kind
    return "other"


def entry_failed(snap: dict, now: float) -> list[dict]:
    """Nothing errors and no entity is unavailable — the entities are gone.

    An integration that fails setup takes everything it provides out of
    the house at once. There is no state to look wrong because there are
    no states, which is why nothing else on this page can see it.

    Each entry is said under its own reason ("Sign-in rejected: Cloud
    thing"), entries failing for the same reason together, and each reason
    gets the one action that fits it — never one list of remedies for
    every entry. The integration's own words follow, paired with the entry
    they belong to. A count is never the first word.
    """
    rows = [e for e in failed_entries(snap) if stuck(e, now)]
    # An entry whose add-on is stopped is `addon.needed_stopped`'s, with the
    # fix that works (start the add-on); reloading it here would not.
    # Any boot: a stopped add-on's own row says what needs it (#1688), so
    # one answer on it ("Leave stopped") covers the integration too.
    from .audit import needed_stopped  # noqa: PLC0415
    claimed = {str(e.get("entry_id")) for _, needs in
               needed_stopped(snap, any_boot=True) for e in needs}
    rows = [e for e in rows if str(e.get("entry_id")) not in claimed]
    # An entry the household answered ("expected, those are unplugged") stays
    # quiet until it changes: loads and fails again after the answer, and it
    # is asked about once more.
    house = House(snap)
    rows = [e for e in rows
            if not house.answered_since(f"entry:{e.get('entry_id')}",
                                        "sys.entry_failed",
                                        e.get("failing_since"))]
    if not rows:
        return []
    groups: dict[str, list[str]] = {}
    said = []
    for e in sorted(rows, key=entry_name):
        groups.setdefault(entry_reason(e), []).append(entry_name(e))
        reason = clean_reason(e.get("reason") or "")
        if reason:
            said.append(f"{entry_name(e)}: {reason}")
    parts, actions = [], []
    for kind, _pattern, label, action in ENTRY_REASONS:
        if kind in groups:
            names = _and(groups[kind])
            parts.append(f"{label}: {names}.")
            actions.append(f"{names}: {action}")
    many = len(rows) > 1
    detail = (" ".join(parts) + " Everything " + ("they provide" if many
                                                  else "it provides")
              + " — entities, services, devices — is missing from Home "
                "Assistant until " + ("they load." if many else "it loads."))
    if said:
        detail += " Home Assistant says — " + "; ".join(said[:5]) + "."
    return [{
        "text": ENTRY_FAILED_TEXT,
        "headline": ENTRY_FAILED_SHOWN,
        "detail": detail,
        "fix": " ".join(actions),
        "severity": "serious",
        "fixable": False,
        "entity_id": "",
        # Each entry, so a Wrong is stored against it and not against the
        # sentence (`entry:` like `device:`, left out of the card's list).
        "items": [f"entry:{e.get('entry_id')}" for e in rows],
    }]


# ---------------------------------------------------------------------------
# sys.history_incomplete — the recorder is missing rows
# ---------------------------------------------------------------------------

def history_incomplete(snap: dict, now: float) -> list[dict]:
    """ONE row when the history Core hands back stops before what the live
    states say happened.

    Measured on a real house: a thermostat's 24-hour window came back as
    156 rows and its 48-hour window as one, and the longer the window the
    earlier the data ended. Every finding read off such a window is a
    reading of the hole — "silent since", "0 W all week", "frozen" — so
    the checks that read windows stand down for this pass (`history_cut`
    is the one answer both halves read) and this says why, once, about
    the recorder rather than once per device.
    """
    cut = history_cut(snap)
    if not cut:
        return []
    probed = int((snap.get("history_health") or {}).get("probed") or 0)
    house = House(snap)
    names = []
    for eid in sorted(cut):
        row = cut[eid]
        names.append(f"{house.label(eid)} (history ends {when(row.get('history_ends'))}, "
                     f"last changed {when(row.get('live_changed'))})")
    return [{
        "text": HISTORY_INCOMPLETE_TEXT,
        "detail": (f"For {len(cut)} of {probed} entities brAIn checked, the "
                   "recorder's history stops before their live state's last "
                   "change: " + join_names(names, limit=HISTORY_NAMED)
                   + ". Findings read off history — a device silent since a "
                     "date, a reading flat all week — are held back until "
                     "it is whole again."),
        "fix": "Settings > System > Logs, filtered to recorder: a database "
               "error, a full disk or a restart that interrupted a write is "
               "the usual cause. Settings > System > Repairs may also list a "
               "recorder issue.",
        "severity": "serious",
        "fixable": False,
        "entity_id": "",
        "evidence": evidence_for(sorted(cut), "history stops early"),
    }]


# ---------------------------------------------------------------------------
# sys.runaway_app — BRUH Task Manager says an app is running away
# ---------------------------------------------------------------------------

def runaway_text(name: str) -> str:
    return f"The {name} app is keeping the processor busy without a break"


def _runaway_sensor(house: House) -> str:
    """Task Manager's "Runaway app" sensor, found by who made it and what it
    is; its entity id is a person's to change. "" on a house without it."""
    return next((str(r["entity_id"]) for r in house.entities
                 if r.get("platform") == "bruh_task_manager"
                 and str(r.get("unique_id") or "").endswith("_runaway_app")
                 and r.get("entity_id") and not r.get("disabled_by")), "")


def runaway_absent(snap: dict) -> str:
    return "" if _runaway_sensor(House(snap)) else (
        "BRUH Task Manager is not set up here")


def runaway_app(snap: dict, now: float) -> list[dict]:
    """One row per app Task Manager says is running away, while it says so.

    The row is about the APP, like an add-on that stopped: its text names it
    and nothing else, so an answer about one app is not an answer about the
    next, and the figures, which move for as long as it runs, are in the
    detail only. The sensor is unknown while Task Manager is not measuring,
    which is no answer either way: the check could not look, and clears
    nothing. brAIn never restarts the app; that is a person's press.
    """
    house = House(snap)
    sensor = _runaway_sensor(house)
    st = house.states.get(sensor) or {}
    state = str(st.get("state") or "")
    if state not in ("on", "off"):
        raise CouldNotLook("BRUH Task Manager is not measuring right now")
    if state == "off" or not house.should_report(sensor, "sys.runaway_app"):
        return []
    out = {}
    for app in (st.get("attributes") or {}).get("apps") or ():
        name = str((app or {}).get("name") or (app or {}).get("slug") or "") \
            if isinstance(app, dict) else ""
        if not name:
            continue
        reason = " ".join(str(app.get("reason") or "").split())
        out[name] = {
            "text": runaway_text(name),
            "detail": (f"{reason} " if reason else "")
            + "BRUH Task Manager counts that as running away.",
            "fix": f"Open {name} and see whether it is busy with something "
                   "you asked it to do. If it is not, restart it from BRUH "
                   "Task Manager. brAIn does not restart it by itself.",
            "severity": "warning",
            "fixable": False,
            "entity_id": "",
            "evidence": [{"entity": sensor, "value": "on"}],
        }
    return [out[name] for name in sorted(out)]


# ---------------------------------------------------------------------------
# sys.old_statistics — history nothing uses, and meters whose history jumped
# ---------------------------------------------------------------------------

OLD_STATISTICS_TEXT = "Home Assistant's long-term statistics need a clean-up"


def old_statistics_card(snap: dict, now: float) -> list[dict]:
    """One row for both, from the month's look (`old_statistics`). The counts
    move, so they are in the headline and never in the text."""
    kept = snap.get("old_statistics") or {}
    if not kept or not old_statistics.worth_a_card(kept):
        return []
    house = House(snap)
    gone, off, spiked = kept["removed"], kept["disabled"], kept["spiked"]
    said, heads = [], []
    if gone:
        n = len(gone)
        whom = f"{n} removed " + ("entity" if n == 1 else "entities")
        heads.append(f"history of {whom}")
        said.append("Home Assistant still keeps long-term statistics for "
                    f"{n} " + ("entity" if n == 1 else "entities")
                    + " it no longer has, such as "
                    + join_names(gone[:3], 3) + ".")
        if off:
            said.append(f"{len(off)} more "
                        + ("belongs to an entity" if len(off) == 1
                           else "belong to entities")
                        + " somebody disabled.")
    if spiked:
        names = join_names([house.label(e) for e in spiked], 5)
        n = len(spiked)
        heads.append("jumps in the history of "
                     + (names if n == 1 else f"{n} energy meters"))
        said.append("The Energy dashboard shows hours that cannot be real for "
                    f"{names}, because the counter behind "
                    + ("it" if n == 1 else "each") + " jumped.")
    said.append("Developer tools › Statistics in Home Assistant lists them.")
    head = " and ".join(heads)
    row = {
        "text": OLD_STATISTICS_TEXT,
        "headline": f"{head[0].upper()}{head[1:]} can be cleaned up",
        "detail": " ".join(said),
        "fix": old_statistics.change(kept),
        "severity": "info",
        "fixable": True,
        "entity_id": "",
    }
    if gone and off:
        row["fix_choices"] = [
            {"label": "Clean up the removed ones", "change": row["fix"]},
            {"label": "The disabled ones too",
             "change": old_statistics.change(kept, disabled=True)}]
    return [row]


CHECKS = [
    {"id": "sys.backup_stale", "area": "backups", "title": "Backups missing or stale",
     "needs": ("supervisor",), "run": backup_stale},
    {"id": "sys.addon_down", "area": "addons", "title": "Add-ons stopped or erroring",
     "needs": ("supervisor",), "run": addon_down},
    {"id": "sys.disk_space", "area": "host", "title": "Disk nearly full",
     "needs": ("supervisor",), "run": disk_space},
    {"id": "sys.recorder_size", "area": "recorder", "title": "Recorder database size",
     "needs": ("recorder",), "run": recorder_size},
    {"id": "sys.brain_disk", "area": "host", "title": "Space brAIn's own files take",
     "needs": ("brain_disk",), "run": brain_disk},
    {"id": "sys.regular_jobs", "area": "addons", "title": "brAIn's own regular jobs",
     "needs": ("on_time",), "run": regular_jobs},
    {"id": "sys.entry_failed", "area": "integrations", "title": "Integrations that did not load",
     "source_title": "Integrations",
     "needs": ("config_entries",), "run": entry_failed},
    {"id": "sys.history_incomplete", "area": "recorder", "title": "Recorder history incomplete",
     "needs": ("history_health",), "run": history_incomplete},
    {"id": "sys.runaway_app", "area": "host", "title": "Apps running away with the processor",
     "needs": ("states", "registry"), "absent": runaway_absent, "run": runaway_app},
    {"id": "sys.old_statistics", "area": "recorder", "title": "Statistics nothing uses",
     "needs": ("old_statistics",), "run": old_statistics_card},
]
