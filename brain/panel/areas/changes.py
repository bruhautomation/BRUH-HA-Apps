"""Every change is a contract: typed fixes, the change history, and undoing one."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time

from aiohttp import web

import actions
import automation_writer
import baselines
import capture
import changes
import checks
import decision_trail
import engine
import findings_store
import fixer
import intents
import interventions
import minecraft_companion
import old_statistics
import personality
import plan_ops
import proposals
import run_queue
import security
import settings_store
import textclip
import tidy
import triage
import typed_fix
import unfix

import areas.action_gate as action_gate_area
import areas.checks as checks_area
import areas.findings as findings_area
import areas.fixes as fixes_area
import areas.look_context as look_context_area
import areas.proposing as proposing_area
import areas.resident_cases as resident_cases_area
import areas.resident_look as resident_look_area
import areas.undo as undo_area
from areas.options import FIX_MAX_TURNS, FIX_TIMEOUT_S, eff_model
from areas.common import (
    _FACTS_CTX, _NAMES, _beat, _claude, _read_shared_memory, _record_usage,
    _submit_memory,
)
from areas.jobs import CHECKS_STATE, _set_job

log = logging.getLogger("brain")

# ---------------------------------------------------------------------------
# Every change is a contract — typed fixes, interventions, the action gate
# and the tripwire. The policy lives in plan_ops / typed_fix / interventions
# / consequence / gate / security; this block is the glue that hands them
# Core and the stores.
# ---------------------------------------------------------------------------

PREVIEW_REPLAY_DAYS = typed_fix.REPLAY_DAYS


def _refuse_plan(plan: dict, why: str) -> dict:
    """A plan the floors (or the writer) would refuse, offered as nothing.

    `parse_plan`'s rule: a list of changes under a refusal reads as a plan
    somebody can approve, so the ops and the steps go with it."""
    summary = str(plan.get("summary") or "").strip()
    return {**plan, "can_fix": False, "ops": [], "steps": [], "preview": [],
            "summary": (summary + " " if summary else "")
            + f"brAIn will not offer this as a change it can make: {why}."}


async def _typed_plan_extras(plan: dict) -> dict:
    """The floors asked at the PLAN, and the preview an edit carries.

    The chokepoint asks again at call time and the writer at write time;
    this is the ask that keeps a card from offering an Apply something
    downstream will refuse. An `edit_automation` op carries the diff of the
    bytes it will change and a replay of the old and new config over the
    recorder's week, so what is approved is what will be written."""
    if not plan.get("can_fix") or not plan.get("ops"):
        return plan
    tokens = await asyncio.to_thread(security.honeytoken_ids)
    refusal = await asyncio.to_thread(
        plan_ops.protected_refusal, plan["ops"], None, tokens) \
        or await action_gate_area._ops_reach(plan["ops"])
    if refusal:
        return _refuse_plan(plan, refusal)
    previews: list[dict] = []
    tz = None
    for op in plan["ops"]:
        if op.get("op") != "edit_automation":
            previews.append({})
            continue
        shown = await asyncio.to_thread(typed_fix.edit_preview, op)
        if shown.get("error"):
            return _refuse_plan(plan, shown["error"])
        # What Apply checks the entry against (`typed_fix.stale_edit`).
        op["before_hash"] = shown["before_hash"]
        entry: dict = {"diff": shown["diff"]}
        try:
            import aiohttp  # noqa: PLC0415

            if tz is None:
                tz, _name = await asyncio.to_thread(baselines.house_timezone)
            end = time.time()
            start = end - PREVIEW_REPLAY_DAYS * 86400
            async with aiohttp.ClientSession() as session:
                entry["replay"] = await undo_area._replay_config(
                    session, op["new_config"], start, end, tz)
                if shown.get("before_config"):
                    entry["replay_before"] = await undo_area._replay_config(
                        session, shown["before_config"], start, end, tz)
        except Exception as exc:  # noqa: BLE001 — the diff still stands
            entry["replay_note"] = f"brAIn could not replay it: {exc}"[:300]
        previews.append(entry)
    plan["preview"] = previews
    return plan


def _typed_hooks() -> typed_fix.Hooks:
    """Core, for `typed_fix.execute`. The same doors every other press uses."""
    import aiohttp  # noqa: PLC0415
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    async def apply_edit(row: dict):
        # The entity Core registered for this config id, read back rather
        # than derived from the alias — `_registry_entity_id`'s rule.
        real, _looked = await proposing_area._registry_entity_id(str(row.get("edits") or ""))
        if real:
            row = {**row, "automation": {"entity_id": real}}
        return await proposing_area._apply_accepted(row)

    async def revert_edit(written: dict) -> str:
        reverted = await asyncio.to_thread(
            unfix.take_back, written, "another part of the same fix failed")
        try:
            await ha_data.call_core_service("automation", "reload")
        except Exception as exc:  # noqa: BLE001 — the bytes are back
            log.warning("could not reload after putting a fix back: %s", exc)
        return "" if reverted.get("ok") else str(reverted.get("error") or
                                                  "it could not be put back")

    async def call(domain: str, service: str, data: dict):
        # Over the WebSocket, so a call Home Assistant refuses fails with
        # its own reason rather than a bare 500 (#2522).
        return await ha_data.call_core_service_answered(domain, service, data)

    async def state(entity_id: str):
        return await ha_data.entity_state(entity_id)

    async def ws(commands: list[dict]) -> list[dict]:
        async with aiohttp.ClientSession() as session:
            return await ha_data._ws_calls(session, commands)

    def ledger(row: dict) -> None:
        typed_fix.append_ledger(row, actions.LEDGER_FILE)

    return typed_fix.Hooks(apply_edit=apply_edit, revert_edit=revert_edit,
                           call=call, state=state, ws=ws, ledger=ledger,
                           reach=action_gate_area._ops_reach)


async def _run_typed_fix(job_id: str, finding: dict) -> None:
    """Carry out an approved plan: the panel's ops first, then the agentic
    one under its contract. Never on a schedule — only `_run_fix` calls
    this, and only `h_finding_apply` queues that.

    The deterministic ops are the panel's own (no model, no shell); the
    `agentic` op is the one `run_agent` run, and it carries
    `BRAIN_CHANGE_CONTRACT` so the MCP chokepoint and the action gate refuse
    anything off the approved list. Every applied plan becomes an
    intervention the follow-up looks come back to."""
    ts = int(finding["ts"])
    plan = finding.get("plan") or {}
    ops = plan.get("ops") or []
    intervention = interventions.new_id(ts)
    done: dict = {}
    try:
        _set_job(job_id, state="fixing", error="")
        started = time.time()
        await asyncio.to_thread(findings_store.set_fix_window, ts,
                                started, None)
        protected = automation_writer.protected_patterns()
        tokens = await asyncio.to_thread(security.honeytoken_ids)
        first, reloads = plan_ops.around_agentic(ops)
        done = await typed_fix.execute(first, _typed_hooks(),
                                       intervention=intervention,
                                       protected=protected, honeytokens=tokens)
        status, result_text, changed, also = "fixed", "", [], []
        run_meta: dict = {}
        if not done["ok"]:
            status = "failed"
            back = (" What it had already changed was put back."
                    if done["rolled_back"] else "")
            result_text = (f"brAIn did not finish this change: "
                           f"{done['error']}.{back}")
        elif plan_ops.has_agentic(ops):
            contract = plan_ops.contract_for(ops, intervention)
            memory = await asyncio.to_thread(_read_shared_memory)
            prompt = fixer.build_prompt(finding, memory=memory,
                                        protected=protected, plan=plan)
            env = {"BRAIN_CHANGE_CONTRACT": json.dumps(contract),
                   "BRAIN_CHANNEL": "fix",
                   "BRAIN_INTERVENTION_ID": intervention}
            result = await _claude(
                engine.run_agent, prompt, fixer.FIX_SYSTEM, eff_model(),
                FIX_TIMEOUT_S, FIX_MAX_TURNS, "fix", job="fix_apply",
                schema=fixer.RESULT_SCHEMA, env=env, priority=run_queue.PRESS)
            _record_usage(result, job_id)
            run_meta = result.get("meta") or {}
            if not result["ok"]:
                status = "failed"
                result_text = (f"The fix run did not complete: "
                               f"{str(result['error'] or '')[:400]}")
            else:
                parsed = fixer.parse_result(result["text"], result.get("data"))
                status = ("needs_you" if parsed["needs_you"] else
                          "fixed" if parsed["ok"] else "failed")
                result_text = fixer.result_text(parsed)
                changed = done["done"] + list(parsed["changed"])
                also = parsed["also_found"]
            if status == "failed":
                back = await _unwind_typed(done)
                if back:
                    result_text = f"{result_text.rstrip(' .')}. {back}"
                    changed = []
            elif reloads:
                # The files that run wrote are only read now.
                read = await typed_fix.execute(reloads, _typed_hooks(),
                                               intervention=intervention)
                changed += read["done"]
                if not read["ok"]:
                    status = "needs_you"
                    result_text = (
                        f"{result_text.rstrip(' .')}. The change is written, "
                        "but Home Assistant did not load it, so the old "
                        f"version still runs: {read['error'].rstrip(' .')}. "
                        "Use Check configuration in Developer tools before "
                        "you restart.")
        else:
            changed = list(done["done"])
            result_text = "brAIn made the change itself: " + "; ".join(changed)
        ended = time.time()
        try:
            await asyncio.to_thread(unfix.note_left, started, ended,
                                    done["journal_ts"])
            files = len(unfix.journal_entries(started, ended,
                                              also=done["journal_ts"]))
            calls = len(unfix.service_calls(started, ended))
        except Exception:  # noqa: BLE001 — accounting, not the fix
            files = calls = None
        await asyncio.to_thread(findings_store.set_fix_window, ts, None,
                                ended, files, calls)
        await asyncio.to_thread(findings_store.set_status, ts, status,
                                result_text, changed)
        if status == "fixed":
            # The follow-up ledger is accounting about a change that has
            # already happened: a write that fails must not turn a fix that
            # worked into one the card calls failed (and so stop offering
            # its Undo). It is said, and the looks simply have nothing to
            # come back to.
            try:
                await asyncio.to_thread(interventions.record, {
                    "id": intervention, "applied_at": ended, "finding_ts": ts,
                    "finding_text": finding.get("text") or "",
                    "finding_key": findings_store.normalize(
                        finding.get("text") or ""),
                    "source": finding.get("source") or "",
                    "steps": plan.get("steps") or [],
                    "kinds": [op.get("op") for op in ops],
                    "contract": plan_ops.contract_for(ops, intervention),
                    "verify_by": plan.get("verify_by"),
                    "expected_effect": plan.get("expected_effect") or "",
                    "entities": plan_ops.entities_named(ops),
                    "journal_ts": done["journal_ts"], "undo": done["undo"],
                    "outcome": status})
            except OSError as exc:
                log.warning("the fix for finding %s worked, but its follow-up "
                            "could not be recorded: %s", ts, exc)
            fixes_area._spawn_fix_verification(ts)
            if changed:
                subjects = resident_look_area._finding_subjects(finding)
                await _submit_memory(
                    f"brAIn fixed this on {time.strftime('%Y-%m-%d')}: "
                    f"{finding.get('text')} — {'; '.join(changed)}",
                    source="fix", subject=subjects[0] if subjects else "",
                    subjects=subjects[1:], record=True,
                    run_id=capture.run_id_from(run_meta))
        if also:
            findings_store.add_many(triage.gate(
                _also_found_rows(also, finding)))
        _set_job(job_id, state="done", error="")
        log.info("finding %s → %s (typed fix %s)", ts, status, intervention)
    except Exception as exc:  # noqa: BLE001 — job errors surface in the UI
        log.warning("typed fix for finding %s failed: %s", ts, exc)
        findings_store.set_fix_window(ts, None, time.time())
        findings_store.set_status(
            ts, "failed",
            result=(f"The fix did not complete: {str(exc)[:400].rstrip(' .')}. "
                    + await _unwind_typed(done)).strip())
        _set_job(job_id, state="error", error=str(exc)[:500])


async def _unwind_typed(done: dict) -> str:
    """Put back what the panel's own half of a plan had changed when the
    rest of it failed, newest first, and say so for the card: `execute`'s
    rule for a failure of its own, never a partial apply. A device it
    switched stays as it is, because putting one back is a press; "" when it
    had done nothing."""
    if not done.get("done"):
        return ""
    hooks = _typed_hooks()
    failed = [why for item in reversed(done.get("undo") or [])
              if (why := await typed_fix.undo_one(item, hooks))]
    said = "What brAIn had already changed was put back." \
        if done.get("undo") else ""
    if failed:
        said = ("brAIn had already done this, and could not put all of it "
                f"back: {'; '.join(done['done'])} ({'; '.join(failed)}).")
    elif done.get("calls"):
        said += (" It had already switched something: History, under Changes "
                 "brAIn made, has it with an Undo.")
    return said.strip()


def _also_found_rows(extras, finding: dict) -> list[dict]:
    """A fix run's "also found" notes, as findings — only the ones that are
    about the house. A note naming an entity the last checks pass did not
    see (a device already deleted) or speaking about the run itself ("I
    changed only the ids") is not a problem anybody can act on, and
    filing it put a card with nothing to do on the list. The names come off
    `_FACTS_CTX`, the registry that pass already read; one too old to
    trust is no registry, and then only the first-person notes go."""
    known = None
    if (_FACTS_CTX.get("entities")
            and time.time() - float(_FACTS_CTX.get("at") or 0)
            < look_context_area.FACTS_REGISTRY_FRESH_S):
        known = _FACTS_CTX["entities"]
    title = f"Noticed while fixing “{textclip.clip(finding.get('text') or '', 60)}”"
    rows = [{"text": extra, "source": "fix", "source_title": title}
            for extra in fixer.house_problems(extras, known)]
    # What the household already settled or said about the thing a note is
    # about (#1665): a device finished with, broken or not watched is not
    # raised again by a fix's aside, and anything else they said about it
    # is quoted on the row.
    try:
        settled, _names = look_context_area._settled_devices()
    except Exception as exc:  # noqa: BLE001 — unread settles nothing
        log.debug("could not read the settled devices for a fix: %s", exc)
        settled = {}
    out = []
    for row in rows:
        # The entities the note names by id, as the registry knows them.
        named = [e for e in dict.fromkeys(_ENTITY_ID_RE.findall(
            str(row.get("text") or ""))) if e in _NAMES]
        gone = next((e for e in named if e in settled), "")
        if gone:
            decision_trail.note(
                "exception", gone, settled[gone], check="fix",
                text=str(row.get("text") or ""))
            continue
        out.append(resident_cases_area._cite_corrections(row, named))
    return out


# An entity id written out in a sentence.
_ENTITY_ID_RE = re.compile(r"(?<![\w.])[a-z_]+\.[a-z0-9_]+(?![\w.])")


# -- restoring what a fix's service calls changed (a press, never a timer) --

RESTORE_SETTLE_S = 2.0
RESTORE_STATUSES = frozenset({"fixed", "failed", "needs_you", "open"})


async def h_finding_restore(request: web.Request) -> web.Response:
    """Put the entities a fix's service calls changed back how they were.

    Read off the before-states the chokepoint recorded, put back with
    `scene.apply` (each domain's own reproduce_state), and then read again,
    because Home Assistant accepting a call is not a light being on. Every
    entity gets its own line: restored, or could not restore and why."""
    finding = checks_area._finding_or_404(request)
    if finding.get("status") not in RESTORE_STATUSES:
        raise web.HTTPConflict(text="this finding is being worked on — wait "
                                    "for it to finish first")
    started = float(finding.get("fix_started") or 0)
    ended = float(finding.get("fix_ended") or 0)
    if started <= 0 or ended <= 0:
        raise web.HTTPConflict(text="brAIn did not record what this fix "
                                    "changed, so there is nothing to put back")
    calls = await asyncio.to_thread(unfix.service_calls, started, ended)
    tokens = await asyncio.to_thread(security.honeytoken_ids)
    plan = unfix.restore_plan(calls, None, tokens)
    if not plan["apply"] and not plan["refused"]:
        raise web.HTTPConflict(text="this fix made no service calls brAIn "
                                    "recorded, so there is nothing to put back")
    iv = await asyncio.to_thread(interventions.for_finding,
                                 int(finding["ts"]))
    rows, text = await _restore_calls(plan, (iv or {}).get("id", ""))

    def note() -> dict:
        findings_store.set_status(int(finding["ts"]), finding["status"],
                                  result=text)
        return findings_area._findings_payload()

    payload = await asyncio.to_thread(note)
    log.info("finding %s: restore — %d back, %d could not be",
             finding["ts"], sum(1 for r in rows if r["restored"]),
             sum(1 for r in rows if not r["restored"]))
    return web.json_response({**payload, "restored": rows, "text": text})


async def _restore_calls(plan: dict, intervention: str = "") -> tuple[list, str]:
    """Carry out a restore plan (`unfix.restore_plan`): set the recorded
    before-states, record that on the ledger as a restore, and read
    every entity again — Home Assistant accepting a call is not a light
    being on. One implementation for a fix's "Put them back" and a row's
    Undo under History › Changes brAIn made."""
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    # The list may have grown since the call: a group holding something on it,
    # or a relay behind it, is not put back either.
    async def reaches(eids) -> str:
        return await action_gate_area._reach_refusal([{"domain": e.split(".", 1)[0],
                                      "entities": [e]} for e in eids])
    if await reaches(plan["apply"]):
        for eid in list(plan["apply"]):
            why = await reaches([eid])
            if why:
                plan["refused"].append((eid, why))
                del plan["apply"][eid]
    errors, after = {}, {}
    if plan["apply"]:
        before = {}
        for eid in plan["apply"]:
            try:
                before[eid] = typed_fix.before_of(await ha_data.entity_state(eid))
            except Exception:  # noqa: BLE001 — recorded as unknown
                before[eid] = {"unknown": True}
        for domain, service, data, eids in unfix.restore_calls(plan):
            row = typed_fix.ledger_row(
                domain, service, eids,
                before={e: before[e] for e in eids}, channel="restore",
                intervention=intervention)
            try:
                await ha_data.call_core_service(domain, service, data)
                row["outcome"] = "ok"
            except Exception as exc:  # noqa: BLE001 — reported per entity
                errors.update(dict.fromkeys(eids, str(exc)))
                row.update(typed_fix.refused(exc))
            typed_fix.append_ledger(row, actions.LEDGER_FILE)
        if len(errors) < len(plan["apply"]):
            await asyncio.sleep(RESTORE_SETTLE_S)
        for eid in plan["apply"]:
            try:
                after[eid] = await ha_data.entity_state(eid)
            except Exception:  # noqa: BLE001
                after[eid] = None
    rows = unfix.restore_report(plan, after, errors)
    return rows, unfix.restore_text(rows)


# -- History › Changes brAIn made ------------------------------------------

def _journal_since(since: float) -> list[dict]:
    """Every edit-journal line since ``since``, whoever wrote it. Malformed
    lines are skipped, the tolerance `brain undo` and `unfix` apply."""
    out: list[dict] = []
    try:
        with open(automation_writer.INDEX, "r", encoding="utf-8",
                  errors="replace") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                    ts = float(row.get("ts") or 0)
                except (ValueError, TypeError, AttributeError):
                    continue
                if isinstance(row, dict) and ts >= since:
                    row["ts"] = ts
                    out.append(row)
    except OSError:
        return []
    return out


def _changes_rows(now: float | None = None) -> list[dict]:
    """Every change brAIn made, as History rows (`changes.build`), read off
    the stores the panel already keeps."""
    now = time.time() if now is None else now
    since = now - changes.CHANGES_DAYS * 86400
    fixes = [f for f in findings_store.listing().get("findings") or []
             if f.get("status") == "fixed"]
    try:
        tokens = security.honeytoken_ids()
    except Exception:  # noqa: BLE001 — a tripwire list that cannot be read
        tokens = ()
    journal = _journal_since(since)
    return changes.build(
        journal=journal, ledger=actions.read_ledger(since),
        fixes=fixes, tidy_batches=tidy.load().get("batches") or [],
        intents=intents.listing(),
        accepted=list(proposals.settled_keys().values()),
        names=dict(_NAMES), mtime=unfix.changed_at, protected=None,
        honeytokens=tokens, now=now, mc_jobs=minecraft_companion.jobs(),
        kept=lambda name: (automation_writer.SNAP_DIR / name).is_file(),
        undone=unfix.nothing_left(journal), took_back=unfix.taken_back(since))


async def h_changes(request: web.Request) -> web.Response:
    """History › Changes brAIn made: newest first, a page at a time, or only
    the ones that can still be undone (`undoable=1`)."""
    try:
        limit = int(request.query.get("limit") or changes.PAGE)
    except ValueError:
        limit = changes.PAGE
    try:
        before = float(request.query["before"]) if request.query.get(
            "before") else None
    except ValueError:
        before = None
    rows = await asyncio.to_thread(_changes_rows)
    if request.query.get("undoable") == "1":
        rows = [row for row in rows if row["press"]]
    return web.json_response({**changes.page(rows, limit, before),
                              "label": changes.label(
                                  personality.assistant_name())})


def _offered(rows: list[dict], rid: str) -> dict:
    """The row a press named, refused unless the list still offers Undo on
    it — the button and the route cannot disagree about what is safe."""
    row = next((r for r in rows if r["id"] == rid), None)
    if row is None:
        raise web.HTTPNotFound(text="that change is no longer on the list")
    if not row.get("press"):
        raise web.HTTPConflict(text=row.get("reason")
                               or "that change cannot be put back")
    return row


_CHANGE_TS = re.compile(r"^\d{1,12}(\.\d{1,6})?$")


async def h_change_edit_undo(request: web.Request) -> web.Response:
    """Put one journalled file back (`automation_writer.revert`, through
    `unfix.revert_edits`, the reverter `brain undo` uses) and reload what
    reads it."""
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    stamp = request.match_info["ts"]
    if not _CHANGE_TS.match(stamp):
        raise web.HTTPNotFound(text="no such change")
    rows = await asyncio.to_thread(_changes_rows)
    _offered(rows, f"edit:{float(stamp):.6f}")
    entry = changes.find_journal(await asyncio.to_thread(
        _journal_since, float(stamp) - 1), float(stamp))
    if entry is None:
        raise web.HTTPNotFound(text="that change is no longer on the list")
    outcome = await asyncio.to_thread(unfix.revert_edits, [entry])
    failures = []
    for domain, service in outcome["reloads"]:
        try:
            await ha_data.call_core_service(domain, service)
        except Exception as exc:  # noqa: BLE001 — the bytes are back either way
            failures.append(f"{domain} would not reload: {exc}")
    if outcome["failed"]:
        raise web.HTTPConflict(text="; ".join(
            why for _p, why in outcome["failed"])[:400])
    text = unfix.summary(outcome, []).replace("the fix had changed", "brAIn had changed")
    # The number, never the URL's string: what goes into the log is parsed.
    log.info("change %.6f put back: %s", float(stamp), entry.get("path"))
    return web.json_response({**changes.page(await asyncio.to_thread(_changes_rows)),
                              "text": "\n\n".join([text] + failures)})


async def h_change_call_undo(request: web.Request) -> web.Response:
    """Put the devices one service call changed back how they were — the
    restore press (`unfix.restore_plan` / `_restore_calls`) over that one
    call's recorded before-state, never-restored rules and all."""
    stamp = request.match_info["ts"]
    if not _CHANGE_TS.match(stamp):
        raise web.HTTPNotFound(text="no such change")
    rows = await asyncio.to_thread(_changes_rows)
    _offered(rows, f"call:{float(stamp):.6f}")
    call = changes.find_call(await asyncio.to_thread(
        actions.read_ledger, float(stamp) - 1), float(stamp))
    if call is None:
        raise web.HTTPNotFound(text="that change is no longer on the list")
    tokens = await asyncio.to_thread(security.honeytoken_ids)
    plan = unfix.restore_plan([call], None, tokens)
    restored, text = await _restore_calls(plan)
    log.info("change %.6f: restore — %d back", float(stamp),
             sum(1 for r in restored if r["restored"]))
    return web.json_response({**changes.page(await asyncio.to_thread(_changes_rows)),
                              "restored": restored, "text": text})


_MC_JOB_ID = re.compile(r"^j[0-9a-f]{6}$")


async def h_change_mcjob_undo(request: web.Request) -> web.Response:
    """Put back everything one Minecraft job changed in the world. The
    faculty keeps the jobs and does the undo (`brain.minecraft_job`), so
    jobs.json keeps one writer; this only asks, and only for a row the list
    still offers Undo on."""
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    job = request.match_info["job"]
    if not _MC_JOB_ID.match(job):
        raise web.HTTPNotFound(text="no such change")
    rows = await asyncio.to_thread(_changes_rows)
    _offered(rows, f"mcjob:{job}")
    try:
        answer = await ha_data.call_with_response(
            "brain", "minecraft_job", {"action": "undo", "job": job})
    except Exception as exc:  # noqa: BLE001 — said, never a 500; the detail is logged
        log.warning("undo of a Minecraft job: the faculty did not answer (%s)", type(exc).__name__)
        raise web.HTTPBadGateway(
            text="The game did not answer, so nothing was put back. Try again in a minute.") from exc
    if isinstance(answer, dict) and answer.get("error"):
        raise web.HTTPConflict(text=str(answer["error"]))
    n = int((answer or {}).get("undone") or 0) if isinstance(answer, dict) else 0
    return web.json_response({**changes.page(await asyncio.to_thread(_changes_rows)),
                              "text": f"Put back {n} change{'s' if n != 1 else ''} "
                                      "in the game."})


async def _undo_intervention(finding: dict) -> list[str]:
    """Reverse the registry changes a typed fix made. Returns the failures.

    The file half rides `unfix.journal_entries(..., also=)`; this is the
    other deterministic half — a rename or an area move carries the value
    it replaced, so putting it back is exact."""
    row = await asyncio.to_thread(interventions.for_finding, int(finding["ts"]))
    if not row:
        return []
    failures = []
    hooks = _typed_hooks()
    for item in reversed(row.get("undo") or []):
        if item.get("kind") == "edit":
            continue      # the journal half reverts it, once
        why = await typed_fix.undo_one(item, hooks)
        if why:
            failures.append(why)
    await asyncio.to_thread(interventions.update, row["id"], status="undone")
    return failures


# -- the follow-up looks ----------------------------------------------------

FOLLOWUP_TICK_S = 600
FOLLOWUP_TIMEOUT_S = 240
FOLLOWUP_STATE: dict = {"running": False, "last_tick": 0, "looks": 0,
                        "regressed": 0, "deferred": 0, "suggested": 0,
                        "last_error": ""}


async def _followup_loop() -> None:
    while True:
        _beat("followups")
        await asyncio.sleep(FOLLOWUP_TICK_S)
        try:
            await _followup_tick(time.time())
        except Exception as exc:  # noqa: BLE001 — never let this kill the loop
            FOLLOWUP_STATE["last_error"] = str(exc)[:200]
            log.warning("follow-up looks failed: %s", exc)


async def _followup_tick(now: float) -> int:
    """Recurrences first (free), then every look whose day has come."""
    if FOLLOWUP_STATE["running"]:
        return 0
    FOLLOWUP_STATE["running"] = True
    looked = 0
    try:
        FOLLOWUP_STATE["last_tick"] = int(now)
        rows = (await asyncio.to_thread(interventions.read))["rows"]
        live = await asyncio.to_thread(findings_store.list_all)
        for row in rows:
            if row.get("status") != "watching":
                continue
            back = interventions.came_back(row, live, findings_store.normalize)
            if back:
                detail = "the problem was reported again"
                await asyncio.to_thread(interventions.mark_regressed,
                                        row["id"], detail, now)
                await _regressed(row, None, detail, now, back)
        for row, day in await asyncio.to_thread(interventions.due, now):
            verdict, detail, how = await _judge_look(row, day, now)
            if verdict is None:
                FOLLOWUP_STATE["deferred"] += 1
                continue
            looked += 1
            FOLLOWUP_STATE["looks"] += 1
            await asyncio.to_thread(interventions.set_look, row["id"], day,
                                    verdict, detail, now, how)
            if verdict == "regressed":
                await _regressed(row, day, detail, now, None)
        return looked
    finally:
        FOLLOWUP_STATE["running"] = False


async def _judge_look(row: dict, day: int, now: float
                      ) -> tuple[str | None, str, str]:
    """`(verdict, detail, how)` — None for a look the gates are holding."""
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    verify = row.get("verify_by") or {}
    kind = verify.get("kind")
    applied = float(row.get("applied_at") or 0)
    if kind in ("trace_within_h", "state_is"):
        target = verify.get("automation") or verify.get("entity")
        try:
            state = await ha_data.entity_state(target)
        except Exception:  # noqa: BLE001 — "could not look"
            state = None
        if kind == "trace_within_h":
            return (*interventions.judge_trace(verify, state, applied, now),
                    "trace")
        return (*interventions.judge_state(verify, state), "state")
    source = str(row.get("source") or "")
    check_id = source[6:] if source.startswith("check:") else ""
    if kind == "finding_clears" or (not kind and check_id):
        if check_id and checks.get_check(check_id) is not None:
            if CHECKS_STATE["running"]:
                return None, "a checks pass is running", "check"
            snapshot = await checks.snapshot.collect(
                now, look=source == old_statistics.SOURCE)
            result = checks.run_all(snapshot, now, only=[check_id])
            if check_id not in result["ran"]:
                return ("could_not_check",
                        str(result["skipped"].get(check_id)
                            or result["errors"].get(check_id)
                            or "the check could not run")[:300], "check")
            keys = {findings_store.normalize(f["text"])
                    for f in result["findings"]}
            if row.get("finding_key") in keys:
                return "regressed", f"{check_id} reports it again", "check"
            return "held", f"{check_id} no longer reports it", "check"
    # Nothing deterministic can say: a cheap look, gated like every
    # scheduled run, and "could not check" if the gates hold it too long.
    why = resident_look_area._resident_gate(settings_store.load())
    if why:
        if interventions.overdue(row, day, now):
            return "could_not_check", f"brAIn could not look: {why}", "gated"
        return None, why, "gated"
    result = await _claude(
        engine.run_analyst, interventions.followup_prompt(row, day),
        interventions.FOLLOWUP_SYSTEM, "", FOLLOWUP_TIMEOUT_S, 12, "followup",
        job="followup", schema=interventions.FOLLOWUP_SCHEMA,
        priority=run_queue.SCHEDULED)
    _record_usage(result, f"followup-{row.get('id')}")
    if not result.get("ok"):
        return ("could_not_check",
                f"the look failed: {str(result.get('error') or '')[:200]}",
                "look")
    verdict, reason = interventions.parse_followup(result.get("text") or "",
                                                   result.get("data"))
    return verdict, reason, "look"


async def _regressed(row: dict, day: int | None, detail: str, now: float,
                     live: dict | None) -> None:
    """Reopen the case, citing the intervention; and a repeat is a period."""
    FOLLOWUP_STATE["regressed"] += 1
    text = interventions.came_back_text(row, day, detail)
    ts = int(row.get("finding_ts") or 0)
    current = await asyncio.to_thread(findings_store.get, ts) if ts else None
    if live is not None and int(live.get("ts") or 0) != ts:
        await asyncio.to_thread(findings_store.annotate, int(live["ts"]), text)
    elif current is not None:
        if current.get("status") in ("fixed",):
            await asyncio.to_thread(findings_store.set_status, ts, "open",
                                    text)
        else:
            await asyncio.to_thread(findings_store.annotate, ts, text)
    else:
        created = await asyncio.to_thread(findings_store.add_many, triage.gate([{
            "text": f"{textclip.clip(str(row.get('finding_text') or 'A fixed problem'), 200)}"
                    " — came back after brAIn's fix",
            "detail": text, "source": "followup",
            "source_title": "Follow-up looks",
            "severity": "warning"}]))
        if created:
            log.info("follow-up: reopened %s as a new finding", row.get("id"))
    rows = (await asyncio.to_thread(interventions.read))["rows"]
    key = row.get("finding_key") or ""
    days = interventions.interval_days(rows, key) if key else None
    if days:
        times = sum(1 for r in rows
                    if r.get("finding_key") == key and r.get("regressed_at"))
        made = await asyncio.to_thread(findings_store.add_many, triage.gate(
            [interventions.maintenance_row(row, days, times)]))
        if made:
            FOLLOWUP_STATE["suggested"] += 1
            log.info("follow-up: %s keeps coming back — suggested every %d "
                     "days", key[:60], days)


def routes(app: web.Application) -> None:
    app.router.add_get("/api/changes", h_changes)
    app.router.add_post("/api/changes/edit/{ts}/undo", h_change_edit_undo)
    app.router.add_post("/api/changes/call/{ts}/undo", h_change_call_undo)
    app.router.add_post("/api/changes/mcjob/{job}/undo", h_change_mcjob_undo)
    # Every change is a contract: the restore a fix's calls can be undone
    # with, the action gate's door, and the tripwire. Before the {verb}
    # catch-all for snooze's reason.
    app.router.add_post("/api/finding/{ts}/restore", h_finding_restore)
