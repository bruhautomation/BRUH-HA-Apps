"""House checks — findings that cost nothing.

Every finding brAIn filed used to come out of a Claude run: the analyst
sweeping a category on a schedule, or a study session. Both are told that
an empty list is the honest answer, so most of those runs spent tens of
thousands of tokens to report nothing — while the problems that are
*deterministically* visible (an automation naming an entity that no longer
exists, a device that has been unavailable for a day, a battery running
down on a slope you can draw a line through) were found only when a model
happened to look in the right place.

A check is a pure function from a house snapshot to a list of findings in
the shape the findings inbox already takes. It reads the same registries,
states, statistics and stored traces the analyst reads, and it never calls
Claude. The results go through :func:`findings_store.add_many` under
``source: "check:<id>"`` and ride into the analyst's prompt block with
everything else, which turns the model's job from *discovery* into
*judgement*: "the ledger says these three things — what do they miss, and
which of them matter in this house?"

The bar for a check is the bar the card contract sets for the model:
something is actually wrong, it is specific and checkable, and the fix is
concrete. A check that fires on a healthy house is worse than no check,
because it is the one the person learns to ignore first — every rule below
has a floor or a window for that reason, and the producer scorecard on the
Findings tab is what proves each one earns its place.

**Finding text has to be stable across runs.** The store dedupes by
normalised text, so a number that changes every hour ("9 days left",
"unavailable for 27h") belongs in ``detail``, never in ``text``.
:func:`run_all` hands the fresh details back so the panel can refresh the
rows it already holds.

**A check that did not run must not clear anything.** A snapshot fetch can
fail (the recorder is busy, a WebSocket call times out); the check that
needed it then reports nothing, which is indistinguishable from "the
problem went away". So :func:`run_all` returns which checks actually ran,
and the panel only clears resolved rows for those.

Stdlib only: the snapshot collector (``checks.snapshot``) is the one part
that needs aiohttp, and it imports it lazily, so the test suite can drive
every check against a hand-built house without the add-on runtime.
"""
from __future__ import annotations

import textclip

# ``snapshot`` is imported here too, so ``checks.snapshot.collect`` resolves
# off the package the way server.py calls it; its aiohttp import is lazy,
# inside the collector, so this costs the test suite nothing.
from . import (audit, automation_design, automations,  # noqa: F401
               baseline, chores,
               coverage, dashboards, devices, doors, evening, forecasts, integrations, network, registry,
               safety, security, snapshot, system, tanks, thermal)
from ._util import CouldNotLook, House, history_cut, in_unit_of, num

# The catalog. Order is the order results are filed in, which is also the
# order the Findings tab shows a fresh batch: what breaks an automation
# before what tidies a registry.
CHECKS: list[dict] = [
    # First: a detector reading wet, smoke or gas NOW is the one row in a
    # house that is wrong by itself (see checks/safety.py).
    *safety.CHECKS,
    *automations.CHECKS,
    # What an automation's own definition says it can never do
    # (checks/automation_design.py).
    *automation_design.CHECKS,
    *devices.CHECKS,
    # The networks devices talk through, and what the integrations log —
    # the reason a device keeps dropping off (checks/network.py,
    # checks/integrations.py).
    *network.CHECKS,
    *dashboards.CHECKS,
    *registry.CHECKS,
    *system.CHECKS,
    *integrations.CHECKS,
    # The parts of Home Assistant nothing else read: open repairs, the
    # Energy dashboard, what places people, custom integrations, an
    # add-on an integration needs, HACS (checks/audit.py).
    *audit.CHECKS,
    # Who and what can reach the house — read deterministically, and each
    # rule fires only on a state somebody chose (see checks/security.py).
    *security.CHECKS,
    *forecasts.CHECKS,
    # Last: everything above answers a question with a fixed answer, and
    # these answer one whose answer is different in every house.
    *baseline.CHECKS,
    *evening.CHECKS,
    *doors.CHECKS,
    *chores.CHECKS,
    *tanks.CHECKS,
    *thermal.CHECKS,
]

CHECK_IDS = [c["id"] for c in CHECKS]

# Checks that run but do not reach the Findings tab. A new rule goes here
# FIRST: it files to `shadow_findings` instead of to the findings store,
# nothing renders it, nothing notifies about it, and for a fortnight its
# rows are compared with what was actually filed over the same window.
# It moves out of this set when its precision on the corpus and its
# agreement in shadow both clear the bar — a code change a person makes
# reading those two numbers, because a producer that promoted itself on a
# threshold would be a threshold nobody can see deciding what a house is
# told.
#
# A set with something in it "for now" is how a trial becomes permanent,
# so every entry says when its fortnight started. None is on trial.
SHADOW: frozenset[str] = frozenset()


def is_shadow(check_id: str) -> bool:
    return check_id in SHADOW

# What a group's findings are labelled with on the tab, beside the
# severity. "Automation check" reads better under a card than "check:auto".
GROUP_TITLES = {
    "auto": "Automation check",
    "dev": "Device check",
    "org": "Dashboard check",
    "reg": "Registry check",
    "sys": "System check",
    "forecast": "Forecast",
    "base": "Baseline check",
    "evening": "Bedtime check",
    "chore": "Chore",
    "climate": "Climate check",
    "sec": "Security check",
    "safety": "Safety check",
    # A network check names its network on the card (`source_title` on
    # each catalog entry); this is the group's word where none does.
    "net": "Network check",
    "integ": "Integrations",
    "repairs": "Repairs",
    "energy": "Energy",
    "people": "People",
    "hacs": "HACS",
    "addon": "Add-ons",
}


def source_for(check_id: str) -> str:
    return f"check:{check_id}"


def sources_ran(ran) -> set[str]:
    """The producers a pass may clear rows of: every check that ran, and
    every check a check that ran REPLACED (a catalog entry's `replaces`),
    whose rows nothing else will ever report again — the per-device drop
    checks the two network cards are made of."""
    out = set()
    for cid in ran or ():
        out.add(source_for(cid))
        for old in (get_check(cid) or {}).get("replaces") or ():
            out.add(source_for(old))
    return out


def title_for(check_id: str) -> str:
    """The producer's name on a card: the catalog entry's own
    `source_title` where it has one ("Network (Z-Wave)"), else its group's."""
    own = (get_check(check_id) or {}).get("source_title")
    if own:
        return str(own)
    return GROUP_TITLES.get(check_id.split(".", 1)[0], "House check")


# The checks whose rows go straight onto the list and the phone, with no look
# in between (a catalog entry's `direct`): a rule whose whole condition is a
# reading that means harm, which a model may not judge away.
DIRECT = frozenset(c["id"] for c in CHECKS if c.get("direct"))
DIRECT_SOURCES = frozenset(f"check:{cid}" for cid in DIRECT)


def watches(snap: dict) -> dict[str, dict]:
    """What the event bus watches between passes, off the catalog entries
    with a `watch`: ``{entity_id: {"check", "hold_s", "over", ...}}``. A
    check whose fault is a state held for minutes would otherwise be told
    of it by the next pass, hours later. ``over(state)`` is True, False, or
    None for a state that says nothing."""
    available = snap.get("available") or {}
    out: dict[str, dict] = {}
    for check in CHECKS:
        if not check.get("watch") or any(
                not available.get(n) for n in check.get("needs", ())):
            continue
        for eid, row in check["watch"](snap).items():
            out[eid] = {**row, "check": check["id"]}
    return out


def get_check(check_id: str) -> dict | None:
    for c in CHECKS:
        if c["id"] == check_id:
            return c
    return None


def _watched_only(house: House, cid: str, found: list) -> list:
    """The rows of one check less those about a thing the owner pressed
    Stop watching on (`House.unwatched`: that entity or its device).

    The one reader every check answers to: most ask `should_report` for
    their own entity already, and a row from one that did not — or that
    names its subject only in ``items`` — is held here, with the owner's
    reason on the decision trail, so "no check looks at it again" is true
    of every check rather than of each one that remembered to ask. A row
    is dropped only when every entity it names is unwatched.
    """
    kept = []
    for row in found:
        named = [str(e) for e in [(row or {}).get("entity_id"),
                                  *((row or {}).get("items") or ())]
                 if isinstance(e, str) and "." in e and " " not in e]
        # A reading past a safety limit (`_safety_limit`, `base.unusual`'s
        # freezing line) is raised whatever was typed about the sensor;
        # only Stop watching holds it, as it always did.
        typed = not (row or {}).get("_safety_limit")
        rules = [house.unwatched(e, cid, typed) for e in dict.fromkeys(named)]
        if not named or not all(rules):
            kept.append(row)
            continue
        if not any(t.get("subject") == named[0] and t.get("check") == cid
                   for t in house.snap.get("_trail") or ()):
            house._note({"kind": "exception", "subject": named[0],  # noqa: SLF001
                         "check": cid, "reason": rules[0]["text"],
                         "text": f"scope: {rules[0]['scope']} (Stop watching)"})
    return kept


# How much of the owner's own words a row quotes (`_cite_owner`).
CITE_CHARS = 160


def _cite_owner(house: House, found: list, cid: str = "") -> list:
    """The rows of one check, each about a thing the owner already
    explained (#1675: "it sits inside a cabinet", said with a Wrong on
    another report about it) saying so in their detail: what they told
    brAIn, quoted, so the card is read beside it rather than as if nothing
    had been said. Read off structure (`House.owner_explained`: a rule or a
    Wrong's reason stored against the entity, or against another entity
    of its device under this same check ``cid``; else the newest correction
    about the entity, `snap["owner_said"]`), never over a report's own words
    echoed back, and never twice. An answer about a sibling under another
    check is not about this row (#1834: a phone's health sensors answered
    on a report about its notifications), and a quote is whole or not given
    (`textclip.whole_sentences`, #1852)."""
    try:
        import corrections  # noqa: PLC0415 — lazy: it imports the stores
        echo = corrections.is_report_echo
    except Exception:  # noqa: BLE001
        return found
    said_map = house.snap.get("owner_said")
    said_map = said_map if isinstance(said_map, dict) else {}
    out = []
    for row in found:
        eid = str((row or {}).get("entity_id") or "")
        kept = house.typed_kept(eid) if "." in eid else None
        if kept is not None:
            # A typed answer on a thing that keeps food, water or the home
            # safe is not a set-aside; the row says it was given (#1656
            # review).
            words = " ".join(str(kept.get("text") or "").split())
            lead = ("You said this sensor may be broken"
                    if kept["kind"] == "broken"
                    else "You said this is no longer in use")
            words = textclip.whole_sentences(words, CITE_CHARS)
            cite = f"{lead}: “{words}”" if words else lead + "."
            detail = str(row.get("detail") or "")
            out.append(row if cite in detail else {
                **row, "detail": (detail.rstrip() + " " if detail else "")
                + cite})
            continue
        detail = str((row or {}).get("detail") or "")
        lead = "You told brAIn"
        if "." in eid:
            text = _owner_text(house, eid, cid, said_map)
        else:
            # A row naming several things and no one entity (a frost night
            # naming the outdoor taps and a cold garage) cites what was said
            # about the first of them that has an answer, by its name
            # (#2239): the card uses that thing, so it is read beside it.
            text = ""
            for item in (row or {}).get("items") or ():
                item = str(item or "")
                text = _owner_text(house, item, cid, said_map) \
                    if "." in item and ":" not in item else ""
                if text and not (echo(text)
                                 or text.startswith("you said this is not")
                                 or text in detail):
                    lead = f"You told brAIn about {house.label(item)}"
                    break
                text = ""
        if (not text or echo(text) or text.startswith("you said this is not")
                or text in detail):
            out.append(row)
            continue
        text = textclip.whole_sentences(text, CITE_CHARS)
        if not text:
            out.append(row)
            continue
        out.append({**row, "detail": (detail.rstrip() + " " if detail else "")
                    + f"{lead}: “{text}”"})
    return out


def _owner_text(house: House, eid: str, cid: str, said_map: dict) -> str:
    """What the owner said about ``eid`` that a row of check ``cid`` may
    quote (`_cite_owner`), or "": an answer given about it, or about another
    entity of its device under this same check; else the newest correction
    about it on any card (a reason kept with no rule: an insight card's, a
    fix's)."""
    said = house.owner_explained(eid)
    if said and said.get("via") != eid and said.get("check") != cid:
        said = None
    text = " ".join(str((said or {}).get("text") or "").split())
    if not text or text.startswith("you said this is not"):
        text = " ".join(str(said_map.get(eid) or "").split())
    return text


# How far outside its own usual band (in its own spreads) a row's entity
# must read for that reading to be the measurement that backs the row
# (`_own_evidence`): `resident.USUAL_SPREADS`, the bar a case is held to.
EVIDENCE_SPREADS = 3.0


def _own_evidence(house: House, cid: str, found: list, now: float) -> list:
    """The rows of one check, each carrying what the rule-record hold
    (`triage._record_held`) must read before it holds a row on Wrongs given
    about OTHER reports of the rule (#1680):

    * ``_evidence`` — the entity's own statistics back the row: it reads
      further than `EVIDENCE_SPREADS` of its own spreads from what is usual
      for it at this hour (`baselines.deviation`, what `what_is_normal`
      gives a run), on a baseline that is fresh;
    * ``_floor`` — it is about food, water, heat or security
      (`corrections.record_floor`: a freezer or fridge temperature, a leak,
      smoke or gas sensor, a lock) and none of the household's Wrongs under
      this rule was about it or its device.

    Transient: the store keeps neither key (`findings_store.coerce`)."""
    try:
        import baselines  # noqa: PLC0415 — panel-local
        import corrections  # noqa: PLC0415 — lazy: it imports the stores
    except Exception:  # noqa: BLE001
        return found
    store = house.snap.get("baselines") or {}
    entities = store.get("entities") or {}
    fresh = bool(entities) and not baselines.is_stale(store, now)
    bucket = None
    answers = house.snap.get("answers")
    answers = answers if isinstance(answers, dict) else {}
    out = []
    for row in found:
        eid = str((row or {}).get("entity_id") or "")
        if "." not in eid:
            out.append(row)
            continue
        extra = {}
        entry = entities.get(eid) if fresh else None
        # In the unit its band was measured in (#2236), the sensor's unit
        # being the one the owner said it reports in where they did.
        st = house.read_state(eid)
        value = num(st.get("state"))
        if isinstance(entry, dict) and not entry.get("flat") \
                and value is not None:
            if bucket is None:
                tz, _name = baselines.house_timezone()
                bucket = baselines.hour_of_week(now, tz)
            entry = house.read_baseline(eid, entry)
            value = in_unit_of(value, str((st.get("attributes") or {}).get(
                "unit_of_measurement") or ""), str(entry.get("unit") or ""))
            found_ = baselines.deviation(value, entry, bucket)
            if found_ and abs(found_["sigmas"]) >= EVIDENCE_SPREADS:
                extra["_evidence"] = (
                    "its own readings back it: it reads further from what "
                    "is usual for it than it normally strays")
        family = [eid, *house.siblings(eid)]
        attrs = (house.states.get(eid) or {}).get("attributes") or {}
        reg = house.registry.get(eid) or {}
        klass = str(attrs.get("device_class") or reg.get("device_class")
                    or reg.get("original_device_class") or "")
        if corrections.record_floor(eid, device_class=klass,
                                    name=house.name(eid)) and not any(
                int(((answers.get(e) or {}).get(cid) or {}).get("wrong") or 0)
                for e in family):
            extra["_floor"] = ("it is about food, water, heat or security, "
                               "and the reports marked wrong were about "
                               "other things")
        out.append({**row, **extra} if extra else row)
    return out


def run_all(snap: dict, now: float | None = None,
            only: list[str] | None = None) -> dict:
    """Run every check the snapshot can feed.

    Returns ``{"findings": [...], "shadow": [...], "ran": [ids],
    "skipped": {id: reason}, "errors": {id: message}, "per_check":
    {id: count}, "absent": {id: why}, "withheld": [decision rows]}``.
    ``absent`` names the checks that ran and found nothing because what
    they read is not in this house (a catalog entry's ``absent``
    callable), which coverage says in those words. A check that raises is
    reported under ``errors`` and treated as not run: one bad rule must
    not take the batch down, and must not clear anything either.

    ``unlooked`` is the checks that ran and said they `CouldNotLook`.
    ``shadow`` is the rows from checks in :data:`SHADOW`, split out here
    rather than filtered by the caller — the catalog knows which rules are
    being trialled, and a caller that forgot to filter would put a
    trialled rule straight onto somebody's Findings tab, which is the one
    thing shadow mode exists to prevent. ``ran`` and ``per_check`` span
    both, because a shadow check that ran still ran and still may clear
    its own rows.
    """
    import time as _time
    now = _time.time() if now is None else now
    # A shallow copy carrying the decision trail's scratch list: what a
    # check withheld (a correction, a cap) is written there by
    # `House.should_report` / `House.gave_up` and handed back as
    # ``withheld``, so the checks stay pure over the snapshot and the
    # caller's own dict is never written to.
    snap = {**snap, "_trail": []}
    available = snap.get("available") or {}
    out: list[dict] = []
    hidden: list[dict] = []
    ran: list[str] = []
    skipped: dict[str, str] = {}
    unlooked: list[str] = []
    errors: dict[str, str] = {}
    per_check: dict[str, int] = {}
    absent: dict[str, str] = {}
    house = House(snap)
    for check in CHECKS:
        cid = check["id"]
        if only and cid not in only:
            continue
        missing = [n for n in check.get("needs", ()) if not available.get(n)]
        if missing:
            skipped[cid] = "snapshot is missing " + ", ".join(missing)
            continue
        # A check that reads a window off the recorder says nothing while
        # the recorder is missing rows — and is SKIPPED rather than run
        # empty, because a skipped check clears nothing: "the history had
        # a hole" is not "the sensor recovered". `sys.history_incomplete`
        # is the one row that says why.
        if check.get("reads_history") and history_cut(snap):
            skipped[cid] = ("Home Assistant's history is incomplete this "
                            "pass (sys.history_incomplete)")
            continue
        # A check whose subject is not in this house at all (no HACS, no
        # Matter, no energy dashboard) RAN and found nothing — it may clear
        # its own rows — and says why, so coverage can say "not set up
        # here" rather than "checked, nothing wrong".
        applies = check.get("absent")
        if applies is not None:
            try:
                why = applies(snap)
            except Exception as exc:  # noqa: BLE001 — one rule must not sink the batch
                errors[cid] = f"{type(exc).__name__}: {exc}"[:200]
                continue
            if why:
                ran.append(cid)
                per_check[cid] = 0
                absent[cid] = str(why)
                continue
        try:
            found = check["run"](snap, now) or []
        except CouldNotLook as exc:
            skipped[cid] = str(exc) or "it could not look"
            unlooked.append(cid)
            continue
        except Exception as exc:  # noqa: BLE001 — one rule must not sink the batch
            errors[cid] = f"{type(exc).__name__}: {exc}"[:200]
            continue
        found = _own_evidence(house, cid, _cite_owner(
            house, _watched_only(house, cid, found), cid), now)
        ran.append(cid)
        per_check[cid] = len(found)
        into = hidden if is_shadow(cid) else out
        for f in found:
            f = dict(f)
            f["source"] = source_for(cid)
            f["source_title"] = title_for(cid)
            into.append(f)
    return {"findings": out, "shadow": hidden, "ran": ran, "skipped": skipped,
            "errors": errors, "per_check": per_check, "absent": absent,
            "withheld": list(snap["_trail"]), "unlooked": unlooked}
