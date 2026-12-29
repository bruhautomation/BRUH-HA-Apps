"""When a To Do chore a house check filed is put right without anybody ticking
it off: the check stops reporting it, and after `PASSES` clean passes brAIn
closes it, with the reason on the item and an Undo in History.

A check that says nothing proves nothing on its own. It is also silent when it
could not read what it needed, when somebody told brAIn to stop raising it,
when another check has the report, or when the device it was about is not
answering at all. So a pass is clean for a chore only when the check ran, asked
again without the household's answers finds nothing and holds nothing back, and
the thing itself can be read. Everything else ends the run of clean passes, and
leaves the chore where it was.

A chore that says a device had gone quiet is marked as soon as the device is
heard again (`_Pass.working`, `todo_store.note_working`): the row says since
when it works instead of asking for the job, and one press clears it. Marked
and not closed, because a dying battery comes back for a minute; the two
clean passes above still close what they can prove.

Only the checks named here are believed, so a new check closes nothing until
somebody has thought about what its silence means. Left out on purpose: what
reads a window of history (a quiet week is not a repair), a job somebody does
by hand (`todo_store.UNSEEN_DONE_SOURCES`), and everything about harm. Never a
chore a person typed.

It decides and hands the store its answer (`todo_store.note_clean`). It writes
no memory line: nobody said the thing was done.
"""
from __future__ import annotations

import logging

import checks
import chore_devices
import decision_trail
import findings_store
import todo_store
import triage
from checks import network, system
from checks._util import (RESTART_WINDOW_S, TRAIL_MAX, House, after_restart,
                          domain_of, ha_starts, num)
from checks._batteries import silent_text
from checks.audit import _seen
from checks.security import unprotected_text

log = logging.getLogger("brain.chores")

PASSES = 2
NOTE = "The check no longer reports it."
BACK_NOTE = "Came back: the check reports it again after brAIn closed it."
# A chore brAIn closed whose check reports it again inside this is the same
# chore, back on the list. Later than that it is a new report.
BACK_S = 14 * 86400

# How something is set up. What is wrong stays readable, so a check that no
# longer finds it has seen it put right, or taken away.
SETUP = frozenset({
    "auto.wrong_integration", "auto.dead_ref", "auto.dead_target",
    "auto.dead_service", "auto.never_fired", "auto.duplicate",
    "auto.blueprint_missing", "auto.second_responder", "auto.restart_forgets",
    "auto.tag_never_sent", "org.dashboard_dead_ref",
    "reg.hardware_name", "reg.no_area", "reg.unused_helper",
    "reg.orphan_device", "dev.restored", "sys.backup_stale",
    "sys.addon_down", "sys.disk_space", "sys.recorder_size",
    "sys.entry_failed", "repairs.stale", "energy.missing_stat",
    "integ.custom_unused", "addon.needed_stopped", "sec.lock_cloud_voice",
    "sec.brain_posture", "sec.addon_unprotected"})
# A device, which has to be there and heard from again for each pass that
# counts: one that is gone, or has only its last reading, is not a repair.
DEVICE = frozenset({
    "dev.unavailable", "dev.implausible", "dev.battery_low",
    "dev.zha_unseen", "net.connectivity", "net.silent", "net.zwave_link",
    "net.zigbee_weak", "people.phone_silent", "people.tracker_stale"})
# The device checks whose report is that nothing was heard from it, so hearing
# from it answers the report. A low battery reading or a weak link is not one:
# a remote at 8% that was pressed today still needs its battery.
WENT_QUIET = frozenset({
    "dev.unavailable", "dev.zha_unseen", "dev.zwave_dead", "net.connectivity",
    "net.silent", "people.phone_silent", "people.tracker_stale"})
# An automation nothing can start any more: its devices are what went quiet.
TRIGGER = "auto.trigger_unavailable"
# About one thing, which these may name in more than one sentence.
ONE_SUBJECT = frozenset({"sys.backup_stale", "sys.disk_space",
                         "sys.recorder_size", "sys.entry_failed"})
# What the household told brAIn, by the snapshot's own keys. Without them a
# check says everything it sees.
HOUSEHOLD = ("answers", "corrections", "record", "faulty", "said_broken",
             "facts", "cards", "left_out")
NOT_A_READING = frozenset({"", "unavailable", "unknown", "none"})
NOT_THE_DEVICE = chore_devices.NOT_THE_DEVICE
# `findings_store.ACKNOWLEDGED_SOURCES` waits out the rest.
WELL_UP_PCT = chore_devices.WELL_UP_PCT
# Reports measured over days: a device that reads now still has them.
OVER_DAYS = frozenset({"dev.battery_low", "net.connectivity", "net.silent"})


def back_again(found: list[dict], now: float) -> list[dict]:
    """Put the chores brAIn closed whose check reports them again back on the
    list, with their answers standing again. Asked before the pass files
    anything, so the report is the chore said again and not a second card."""
    muted = triage._muted()
    rows: dict[str, list[dict]] = {}
    for row in found:
        if row.get("source") not in muted:
            rows.setdefault(findings_store.normalize(row["text"]), []).append(row)
    settled = _ledger()
    due = [item["id"] for item in todo_store.listing()["done"]
           if item.get("closed_by") == "check" and now - item["done_at"] < BACK_S
           and any(_about(row, ids) for key, _source, ids in _parts(item, settled)
                   for row in rows.get(key, ()))]
    back = todo_store.came_back(due, now, BACK_NOTE) if due else []
    for item in back:
        findings_store.accept_chore(item)
    return back


def after_pass(result: dict, snapshot: dict, now: float) -> list[dict]:
    """Judge every open chore a check filed by the pass that just ran, and
    close the ones found put right `PASSES` times. Returns those."""
    if any(0 <= now - start < RESTART_WINDOW_S for start in ha_starts(snapshot)):
        # Half the house is still coming back.
        return []
    look = _Pass(result, snapshot, now)
    runs: dict[int, dict] = {}
    closing: dict[int, str] = {}
    reported: set[int] = set()
    working: dict[int, dict] = {}
    for item in todo_store.listing()["items"]:
        if item["origin"] != "finding" or item.get("valid_until"):
            continue
        run = item.get("clean") or {}
        why, heard = look.judge(item)
        working[item["id"]] = look.working(item, why == REPORTED)
        if why:
            log.debug("chore %s stays: %s", item["id"], why)
            if run:
                runs[item["id"]] = {}
            if why == REPORTED and item.get("kept"):
                reported.add(item["id"])
        elif item.get("kept") or (run and (
                now - run["at"] < todo_store.CHORE_SETTLE_S
                or (heard and heard <= run["heard"]))):
            # Somebody put it back, or this is the same look taken twice.
            continue
        elif run.get("n", 0) + 1 >= PASSES:
            closing[item["id"]] = NOTE
        else:
            runs[item["id"]] = {"n": run.get("n", 0) + 1, "at": int(now),
                                "heard": heard}
    todo_store.note_working(working, now)
    if not (runs or closing or reported):
        return []
    closed = todo_store.note_clean(runs, closing, reported, now)
    for item in closed:
        findings_store.lapse_chore(item)
        decision_trail.note(
            "chore_closed", item["entity_id"], "the check no longer reports it, "
            f"{PASSES} times in a row", check=item["source"].removeprefix("check:"),
            text=item["text"])
        log.info("closed a chore its check no longer reports: %s", item["text"])
    return closed


REPORTED = "the check still reports it"


def _ledger() -> dict[str, dict]:
    return {str(e.get("key") or ""): e for e in findings_store.settled_listing()}


def _parts(item: dict, settled: dict[str, dict]) -> list[tuple[str, str, set]]:
    """`(key, source, what it is about)` for every report the chore holds. A
    folded one's source and a grouped report's things are on its answer."""
    about = {item.get("finding_key"): (item["entity_id"], item["source"])}
    for row in item.get("also") or ():
        about.setdefault(row["finding_key"], (row["entity_id"], ""))
    out = []
    for key, _claim in todo_store.keys_of(item):
        entity, source = about[key]
        entry = settled.get(key) or {}
        source = source or str(entry.get("source") or "")
        named = {entity} if entity else set(entry.get("items") or ())
        if entity and source.removeprefix("check:") in DEVICE:
            named |= set(entry.get("items") or ())
        out.append((key, source, named))
    return out


def _ids(row: dict, every: bool = True) -> set[str]:
    """What a report is about: the entity it is filed on, else the things it
    lists. ``every``: both, for a report about several devices."""
    entity = str(row.get("entity_id") or "")
    listed = {str(i) for i in row.get("items") or ()}
    return ({entity} if entity else set()) | (
        listed if every or not entity else set())


def _about(row: dict, named: set) -> bool:
    """Whether a report under the same words is about the same things."""
    ids = _ids(row)
    return not named or not ids or bool(ids & named)


class _Pass:
    """One pass of the checks, asked about chores."""

    def __init__(self, result: dict, snapshot: dict, now: float):
        self.snapshot, self.now = snapshot, now
        self.house = House(snapshot)
        self.ran = set(result.get("ran") or ()) - set(result.get("absent") or ())
        self.found = result.get("findings") or []
        self.keys: dict[str, list[dict]] = {}
        for row in self.found:
            self.keys.setdefault(findings_store.normalize(row["text"]), []).append(row)
        self.settled = _ledger()
        self.muted = triage._muted()
        self.starts_known = bool((snapshot.get("available") or {}).get("actions")
                                 or ha_starts(snapshot))
        self._asked: dict[str, tuple[list, list] | None] = {}
        self.names = {e: {"name": self.house.name(e), "class": self.house._class_of(e),
                          **({"device": dev["id"],
                              "device_name": self.house.device_name(dev)}
                             if (dev := self.house.device_of(e)) else {})}
                      for e in {*self.house.states, *self.house.registry}}

    def judge(self, item: dict) -> tuple[str, int]:
        """`(why this pass is not clean, 0)`, or "" and when what it is about
        was last heard from (0 for what is not a device)."""
        parts = _parts(item, self.settled)
        for key, _source, named in parts:
            if any(_about(row, named) for row in self.keys.get(key, ())):
                return REPORTED, 0
        if not parts:
            return "no check's report is behind it", 0
        since = max(item["added_at"], item["came_back"])
        heard = []
        for key, source, named in parts:
            why, at = self._part(key, source, named, since)
            if why:
                return why, 0
            if at:
                heard.append(at)
        return "", int(min(heard)) if heard else 0

    def working(self, item: dict, reported: bool = False) -> dict:
        """What the item said was quiet, and since when each of those has been
        working again (`todo_store.note_working`). Read off what each report
        was (its check, its kind of fault, or evidence that gave no reading),
        never off its words, and only where the device itself was heard after
        the item was made. An item that asks for anything else has none."""
        since = max(item["added_at"], item["came_back"])
        gone = {item.get("finding_key"): item.get("gone")}
        gone.update((r["finding_key"], r.get("gone")) for r in item.get("also") or ())
        quiet: dict[str, list[str]] = {}
        back: dict[str, tuple[float, bool] | None] = {}
        batteries: dict[str, list[str]] = {}
        must: dict[str, list[str]] = {}
        still: list[str] = []
        for key, source, named in _parts(item, self.settled):
            entry = self.settled.get(key) or {}
            own = key == item.get("finding_key")
            # What was reported by its entity; any other is a device the item's
            # words name, under whichever of its entities came first.
            told = {*named, *(str(i) for i in entry.get("items") or ()),
                    *(item.get("things") or () if own else ())}
            if source.removeprefix("check:") == TRIGGER:
                named = set(chore_devices.about(item, self.names).values()
                            if own else ())
            elif not source.startswith("check:"):
                named = {*named, *(str(i) for i in entry.get("items") or ()),
                         *(chore_devices.about(item, self.names, {}).values()
                           if own else ())}
            power = self._asks_power(source, entry, named)
            if not named or not (power or self._was_quiet(
                    key, source, named, entry, gone.get(key))):
                return {"quiet": {}, "back": {}, "power": {}, "must": {}, "reported": []}
            for eid in sorted(named, key=lambda e: (e not in told, e)):
                family = {eid, *self.house.siblings(eid)}
                same = next((e for e, kept in quiet.items() if set(kept) & family), "")
                if eid in told:
                    must.setdefault(same or eid, []).append(eid)
                if same:
                    continue        # one device, said under two of its entities
                quiet[eid] = [eid, *sorted(e for e in family - {eid} if
                                           domain_of(e) not in NOT_THE_DEVICE)]
                if power:
                    batteries[eid] = [e for e in quiet[eid] if (
                        self.names.get(e) or {}).get("class") == "battery"]
                over = {str(r.get("source") or "").removeprefix("check:")
                        for r in self.found if _ids(r) & family}
                if over & OVER_DAYS or reported and \
                        source.removeprefix("check:") in OVER_DAYS:
                    still.append(eid)
                back[eid] = (0.0, False) if reported or over & (
                    WENT_QUIET | OVER_DAYS) else self._back(
                        must.get(eid, ()), eid, quiet[eid], since,
                        batteries.get(eid, ()), power)
        for eid, told in must.items():
            if back[eid] and not all(self._reads(e) for e in told):
                back[eid] = (0.0, False)
        return {"quiet": quiet, "back": back, "power": batteries, "must": must,
                "reported": still}

    def _was_quiet(self, key, source, named, entry, gone) -> bool:
        cid = source.removeprefix("check:")
        if source.startswith("check:"):
            return cid in WENT_QUIET or cid == TRIGGER or (
                cid == "dev.battery_low" and all(
                    key == findings_store.normalize(silent_text(self._who(e)))
                    for e in named))
        return bool(gone) or entry.get("fault") == "silent"

    def _asks_power(self, source, entry, named) -> bool:
        """A report brAIn's own look made about a battery: answered by a new
        one, which is a reading well up again."""
        return not source.startswith("check:") and bool(named) and (
            entry.get("fault") == "battery" or all(
                (self.names.get(e) or {}).get("class") == "battery" for e in named))

    def _back(self, must, eid: str, family: list, since: float, batteries,
              power: bool) -> tuple[float, bool] | None:
        """`chore_devices.works` for one device, off this pass's snapshot."""
        rows = {e: self.house.states[e] for e in family if e in self.house.states}
        if power and not batteries:
            return 0.0, False       # nothing says how full its battery is
        found = chore_devices.works(
            must, rows, since, self.now, power=batteries,
            proof=network.last_heard(self.house, eid) or 0.0,
            rewritten=lambda at: after_restart(self.snapshot, at))
        # With no record of the restarts, a new time may only be one.
        return found if not found or not found[0] or self.starts_known else None

    def _who(self, eid: str) -> str:
        """The name `dev.battery_low` gives what this battery is in."""
        dev = self.house.device_of(eid)
        return self.house.device_name(dev) if dev else self.house.name(eid)

    def _part(self, key: str, source: str, named: set, since: float) -> tuple[str, float]:
        cid = source.removeprefix("check:")
        if not source.startswith("check:") or cid not in SETUP | DEVICE:
            return "its silence proves nothing", 0
        if key in self.keys:
            return "the check still reports something under these words", 0
        if cid not in self.ran or checks.is_shadow(cid):
            return "the check did not look", 0
        if source in self.muted:
            return "the household muted the check", 0
        errors = self.snapshot.get("errors") or {}
        available = self.snapshot.get("available") or {}
        needs = {"states", "registry", *(checks.get_check(cid).get("needs") or ())}
        if any(errors.get(n) or not available.get(n) for n in needs):
            return "part of what it reads could not be read", 0
        entry = self.settled.get(key) or {}
        if (source in findings_store.ACKNOWLEDGED_SOURCES
                and not entry.get("lapsed_at")
                and not (cid == "dev.battery_low" and named and all(
                    (num(self._state(e)) or 0) >= WELL_UP_PCT for e in named))):
            return "a reading like this comes and goes", 0
        device = cid in DEVICE
        reach = set(named)
        if device:
            for eid in named:
                reach.update(self.house.siblings(eid))
            if any(_ids(row) & reach for row in self.found if str(
                    row.get("source") or "").startswith(("check:dev.", "check:net."))):
                return "another check reports the device", 0
        words, read = self._addon(key)
        if not read:
            return "part of what it reads could not be read", 0
        why = self._still_there(cid, words, reach, device)
        if why:
            return why, 0
        return self._readable(cid, named, since)

    def _state(self, eid: str) -> str:
        return str((self.house.states.get(eid) or {}).get("state") or "")

    def _reads(self, eid: str) -> bool:
        return self._state(eid).strip().lower() not in NOT_A_READING

    def _addon(self, key: str) -> tuple[set[str], bool]:
        """`(the words this report may be under, whether what it is about was
        read)`. A stopped add-on is said in one of two sentences, and which one
        may change while it is down; one whose own page did not answer carries
        none of its settings, which reads the same as nothing wrong."""
        for addon in system._sup(self.snapshot).get("addons") or ():
            if not isinstance(addon, dict):
                continue
            said = {findings_store.normalize(t) for t in system.addon_texts(addon)}
            if key in said:
                return said, "boot" in addon or addon.get("state") == "started"
            name = str(addon.get("name") or addon.get("slug") or "")
            if key == findings_store.normalize(unprotected_text(name)):
                return {key}, "protected" in addon
        return {key}, True

    def _ask(self, cid: str) -> tuple[list, list] | None:
        """`(rows, what it held back)` from the check, asked without the
        household's answers and with anything that was not read taken to be as
        bad as it can be. None when it could not look."""
        if cid not in self._asked:
            snap, trail = self.snapshot, []
            sup = system._sup(snap)
            host = sup.get("host") or {}
            asked = {
                **snap, **{k: type(snap[k])() for k in HOUSEHOLD if snap.get(k)},
                "_trail": trail,
                "recorder": {**(snap.get("recorder") or {}), "db_bytes": (
                    (snap.get("recorder") or {}).get("db_bytes") or 10**15)},
                "supervisor": {
                    **sup, "host": host if None not in system._floats(host)
                    else {"disk_free": 0, "disk_total": 1}},
                "config_entries": [_unsettled(e) for e in
                                   snap.get("config_entries") or ()],
            }
            try:
                rows = checks.get_check(cid)["run"](asked, self.now) or []
                self._asked[cid] = (rows, trail) if len(trail) < TRAIL_MAX else None
            except Exception as exc:  # noqa: BLE001 — `CouldNotLook` too
                log.debug("could not ask %s about its chores: %s", cid, exc)
                self._asked[cid] = None
        return self._asked[cid]

    def _still_there(self, cid: str, words: set, reach: set, device: bool) -> str:
        asked = self._ask(cid)
        if asked is None:
            return "the check could not look"
        rows, trail = asked
        for row in rows:
            said = {findings_store.normalize(t) for t in (
                row.get("text"), *(row.get("was") or ())) if t}
            if said & words or cid in ONE_SUBJECT or _ids(row, device) & reach:
                return "asked with nothing left out, the check still finds it"
        for row in trail:
            if (str(row.get("subject") or "") in reach
                    or findings_store.normalize(row.get("text") or "") in words):
                return "the check held it back"
        return ""

    def _readable(self, cid: str, named: set, since: float) -> tuple[str, float]:
        """Whether what the chore is about can be read now; for a device, when
        it was last heard from, which has to be after the chore was made."""
        if cid not in DEVICE:
            if cid.startswith(("auto.", "dev.")) and any(
                    not self._reads(e) for e in named
                    if e in self.house.states or e in self.house.registry):
                return "it is not answering", 0
            return "", 0
        if not named or not self.starts_known:
            return "nothing says when it was last heard from", 0
        heard = []
        for eid in named:
            if not self._reads(eid):
                return "it is not answering", 0
            stamps = [
                at for at in (_seen(self.house.states[e])
                              for e in (eid, *self.house.siblings(eid))
                              if self._reads(e)
                              and domain_of(e) not in NOT_THE_DEVICE)
                if at and not after_restart(self.snapshot, at)]
            if not stamps or max(stamps) <= since:
                return "it has not been heard from since", 0
            heard.append(max(stamps))
        return "", min(heard)


def _unsettled(entry: dict) -> dict:
    """A connection that is neither loaded nor switched off, as one that
    failed: on its way up is not up."""
    if (not isinstance(entry, dict) or entry.get("disabled_by")
            or entry.get("source") == "ignore" or entry.get("state") == "loaded"):
        return entry
    return {**{k: v for k, v in entry.items() if k != "failing_since"},
            "state": system.ENTRY_FAILED_STATES[-1]}
