"""The action gate, the tripwire and the house rules."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from pathlib import Path

from aiohttp import web

import automation_writer
import consequence
import engine
import findings_store
import gate
import house_rules
import interventions
import minecraft_approvals
import minecraft_companion
import numfmt
import personality
import run_queue
import security
import settings_store
import usage_store

import areas.changes as changes_area
import areas.findings as findings_area
import areas.notify as notify_area
import areas.own_work as own_work_area
import areas.proposing as proposing_area
import areas.signals_in as signals_in_area
import areas.status as status_area
from areas.options import RULES_PERSON_ONLY, eff_skip_permissions, yolo_mode
from areas.common import (
    _FACTS_CTX, _claude, _exc_text, _findings_notify_target, _json_body,
    _local_now, person_only,
)

log = logging.getLogger("brain")

# -- the action gate --------------------------------------------------------

GATE_TIMEOUT_S = 18
GATE_REGISTRY_TTL_S = 60
_GATE_REGISTRY: dict = {"at": 0.0, "maps": None}


async def _gate_registry() -> dict | None:
    """Entity → area, areas, device → entities; cached a minute."""
    import aiohttp  # noqa: PLC0415
    import ha_data  # noqa: PLC0415

    now = time.time()
    if _GATE_REGISTRY["maps"] is not None and \
            now - _GATE_REGISTRY["at"] < GATE_REGISTRY_TTL_S:
        return _GATE_REGISTRY["maps"]
    try:
        async with aiohttp.ClientSession() as session:
            regs = await asyncio.wait_for(ha_data.get_registries(session),
                                          proposing_area.REGISTRY_LOOKUP_S)
    except Exception as exc:  # noqa: BLE001 — "I could not look"
        log.debug("gate: registries unreadable: %s", exc)
        return None
    area_ids = regs.get("entity_area_id") or {}
    names = {}
    for eid, aid in area_ids.items():
        names[aid] = (regs.get("entity_area") or {}).get(eid, aid)
    area_entities: dict[str, list] = {}
    for eid, aid in area_ids.items():
        area_entities.setdefault(aid, []).append(eid)
    device_entities: dict[str, list] = {}
    for eid, did in (regs.get("entity_device") or {}).items():
        device_entities.setdefault(did, []).append(eid)
    maps = {"entity_area": area_ids, "area_names": names,
            "area_entities": area_entities, "device_entities": device_entities,
            "twins": regs.get("switch_twins") or {},
            "on_device": regs.get("on_device") or {},
            "radio": regs.get("radio") or {}}
    _GATE_REGISTRY.update(at=now, maps=maps)
    return maps


# How many states are read one at a time before the whole list is cheaper.
REACH_ONE_BY_ONE = 12


async def _reach(start: list, entities: list) -> dict:
    """`brain_reach.closure`, answered by Home Assistant: what these scripts,
    scenes and automations act on, and the members of these groups. Never
    raises; what would not be read is None in the answer."""
    import aiohttp  # noqa: PLC0415
    import ha_data  # noqa: PLC0415

    rules = automation_writer.reach_rules()
    patterns = automation_writer.protected_patterns()
    walk = rules.closure(start, entities)
    async with aiohttp.ClientSession() as session:
        try:
            asks = next(walk)
            while True:
                told: dict = {}
                cmds = {ask: ({"type": "search/related",
                               "item_type": ask[1].split(".", 1)[0],
                               "item_id": ask[1]} if ask[0] == "related" else
                              {"type": f"{ask[1].split('.', 1)[0]}/config",
                               "entity_id": ask[1]})
                        for ask in asks if ask[0] != "members"}
                try:
                    if cmds:
                        told = dict(zip(cmds, await asyncio.wait_for(
                            ha_data._ws_commands(session, list(cmds.values())),
                            proposing_area.REGISTRY_LOOKUP_S)))
                    for ask, answer in told.items():
                        if ask[0] == "config":
                            told[ask] = (answer or {}).get("config")
                    wanted = [what for kind, what in asks if kind == "members"]
                    unread: set = set()
                    if len(wanted) > REACH_ONE_BY_ONE:
                        every = await ha_data._rest_get(session, "/states")
                        rows = {str(r.get("entity_id")): r for r in every}
                    else:
                        rows = await ha_data.entity_states(wanted)
                        unread = getattr(rows, "unanswered", unread)
                    for eid in wanted:
                        twins = ()
                        if rules.has_covered_half(eid, patterns):
                            twins = ((await _gate_registry() or {}).get("twins")
                                     or {}).get(eid) or ()
                        told[("members", eid)] = rules.members_answer(
                            eid, rows.get(eid), eid not in unread, twins)
                except Exception as exc:  # noqa: BLE001 — "I could not look"
                    log.debug("could not read what %s acts on: %s", asks[:3],
                              exc)
                asks = walk.send([told.get(ask) for ask in asks])
        except StopIteration as done:
            return done.value


def _radio_reaches(ids: list, data: dict, maps: dict | None, patterns) -> str:
    """Why a call straight to a radio device writes to a protected entity's,
    or ""."""
    address = str(data.get("ieee") or "").strip().lower()
    own = ((maps or {}).get("radio") or {}).get(address)
    if not maps or (address and not own):
        return ("brAIn could not check which device it writes to against the "
                "protected list")
    for device, there in (maps.get("on_device") or {}).items():
        if device != own and not any(e in ids for e in there):
            continue
        held = next((e for e in there
                     if automation_writer.is_protected(e, patterns)), "")
        if held:
            return f"it writes to the device of {held}, a protected entity"
    return ""


async def _held_by(key: str, sid: str) -> list | None:
    """The entities Home Assistant finds under an area, device, label or floor,
    or None when it would not say (a version from before it could be asked)."""
    import aiohttp  # noqa: PLC0415
    import ha_data  # noqa: PLC0415

    try:
        async with aiohttp.ClientSession() as session:
            told = await asyncio.wait_for(ha_data._ws_commands(
                session, [{"type": "extract_from_target",
                           "target": {key: [sid]}}]), proposing_area.REGISTRY_LOOKUP_S)
    except Exception as exc:  # noqa: BLE001 — "I could not look"
        log.debug("could not read what is under %s: %s", key, exc)
        return None
    return (told[0] or {}).get("referenced_entities")


async def _reach_refusal(calls=(), configs=()) -> str:
    """Why these calls, or these automations, may not go ahead for what they
    act on without naming it: a script, a scene or a group that reaches a
    protected entity. "" when nothing does, or nothing is protected.

    What a call or a config names itself is `plan_ops.protected_refusal`'s
    and `automation_writer._protected_refusal`'s; the MCP chokepoint asks all
    of it for Claude's own calls, and these are the panel's. ``configs`` are
    ``(new, old)``: a step an automation held before the edit is its owner's.
    """
    patterns = automation_writer.protected_patterns()
    if not patterns:
        return ""
    rules = automation_writer.reach_rules()
    start: list = []
    entities: list = []

    async def radio(data: dict, ids: list) -> str:
        ids = [str(e).lower() for e in [*ids, *rules.values(data.get("entity"))]]
        inside = await _reach([], ids)      # a group is sent to its members
        return (rules.radio_unsaid(data, ids)
                or next((f"{what} {why}" for what, _, why in inside["unread"]), "")
                or _radio_reaches([*ids, *inside["entities"]], data,
                                  await _gate_registry(), patterns))

    for call in calls:
        data = call.get("data") or {}
        what = f"{call.get('domain')}.{call.get('service')}"
        if rules.is_a_sentence(call.get("domain"), call.get("service"), data):
            return (f"{what} hands an assistant a sentence, and what it does "
                    "with that cannot be checked against the protected list")
        named, _loose = consequence.payload_entities(data)
        ids = [*(call.get("entities") or []), *named]
        if str(call.get("domain")).lower() in rules.RADIO_DOMAINS:
            why = await radio(data, ids)
            if why:
                return f"{what}: {why}"
        start += rules.containers(call.get("domain"), call.get("service"), ids)
        entities += ids
    for new, old in configs:
        now = rules.read(new, old)
        for name, data in now["radio"]:
            why = await radio(data, rules.values(data["entity_id"]))
            if why:
                return f"A {name} step: {why}"
        start += now["runs"]
        entities += now["entities"]
    if not (start or entities):
        return ""
    found = await _reach(start, entities)
    halves = rules.wants_halves(found, patterns)
    maps = await _gate_registry() if found["scopes"] or halves else {}
    if halves and not maps:
        return ("brAIn could not read which switches are shown as another "
                "device, so this cannot be checked against the protected list")
    for container in found["related"]:
        if rules.untold(found, container) or container in found["no_steps"]:
            return (f"brAIn could not read what {container} acts on from Home "
                    "Assistant, so it cannot be checked against the protected "
                    "list")
    for container, name, data in found["radio"]:
        why = await radio(data, rules.values(data["entity_id"]))
        if why:
            return f"{container} calls {name}: {why}"
    inside: list = []
    for key, sid, kind, container in found["scopes"]:
        reached = ((maps or {}).get({"area_id": "area_entities",
                                     "device_id": "device_entities"}
                                    .get(key, "")) or {}).get(sid)
        # A device that is part of another is in its room without saying so.
        told = await _held_by(key, sid)
        if told is not None:
            reached = list(dict.fromkeys([*(reached or []), *told]))
        if reached is None:
            return (f"{container} acts on a whole {key.replace('_id', '')} "
                    "brAIn cannot check against the protected list")
        reached = [e for e in reached if rules.acts_on(kind, e)]
        if kind in rules.RADIO_DOMAINS:     # the whole device, hidden or not
            reached += [e for d, there in ((maps or {}).get("on_device") or {}).items()
                        if d == sid or set(there) & set(reached) for e in there]
        inside += reached
        held = next((e for e in reached
                     if automation_writer.is_protected(e, patterns)), "")
        if held:
            return (f"{container} acts on a whole {key.replace('_id', '')} "
                    f"with {held} in it, a protected entity")

    def held_by(what: dict) -> str:
        return rules.protected_in(
            what, patterns,
            lambda eid: automation_writer.is_protected(eid, patterns),
            (maps or {}).get("twins"))

    # And the groups in it.
    return held_by(found) or (held_by(await _reach([], inside)) if inside else "")


async def _ops_reach(ops: list) -> str:
    """`_reach_refusal` for a plan's own steps. An `agentic` step's calls are
    Claude's and meet the chokepoint."""
    return await _reach_refusal(
        [op for op in ops if op.get("op", "call_service") == "call_service"],
        [(op["new_config"], await asyncio.to_thread(
            automation_writer.entry_now, op.get("id") or ""))
         for op in ops if op.get("op") == "edit_automation"])


async def _gate_view(tool: str, args: dict, exposed_only: bool,
                     states: bool = True) -> consequence.View:
    """What the gate is allowed to know: registries, closed states, members.

    `states` is the model's half: entity states only ever reach the gate's
    prompt, so the switch path, which asks no model, does not read them —
    up to forty REST round trips that could otherwise run the read past
    GATE_TIMEOUT_S and turn the answer into a question."""
    import ha_data  # noqa: PLC0415

    read = await _gate_registry()
    maps = read or {}
    view = consequence.View(
        rooms_unread=read is None,
        entity_area=maps.get("entity_area") or {},
        area_names=maps.get("area_names") or {},
        area_entities=maps.get("area_entities") or {},
        device_entities=maps.get("device_entities") or {},
        protected=automation_writer.protected_patterns(),
        honeytokens=set(await asyncio.to_thread(security.honeytoken_ids)))
    first = consequence.resolve(tool, args, view)
    wanted = [e["entity_id"] for e in first["entities"]]
    containers = [e for e in wanted
                  if e.split(".", 1)[0] in consequence.CONTAINER_DOMAINS]
    # A light group is one light until something protected is in it, so its
    # members are only listed for that; a house rule reads them on their own.
    ruled = any(r.get("compiled") for r in
                (await asyncio.to_thread(house_rules.load))["rules"])
    groups = [e for e in wanted if e not in containers] \
        if view.protected or ruled else []
    if containers or groups:
        found = await _reach(containers, groups)
        for container, answer in found["related"].items():
            if isinstance(answer, dict):
                view.members[container] = [
                    str(e) for e in answer.get("entity") or []
                    if str(e) != container]
            elif container not in containers:
                view.unread.append(f"what {container} reaches could not be read")
        for eid, via in found["entities"].items():
            root = via
            while root not in found["related"] and root not in wanted \
                    and root in found["entities"]:
                root = found["entities"][root]
            if via in found["related"] or automation_writer.is_protected(
                    eid, view.protected):
                held = view.members.setdefault(root, [])
                if eid not in held:
                    held.append(eid)
            if via not in found["related"]:
                view.grouped.setdefault(via, []).append(eid)
        for key, sid, kind, container in found["scopes"]:
            for eid in (view.area_entities if key == "area_id" else
                        view.device_entities).get(sid) or []:
                if not automation_writer.reach_rules().acts_on(kind, eid):
                    continue
                view.grouped.setdefault(sid, []).append(eid)
                if automation_writer.is_protected(eid, view.protected):
                    view.members.setdefault(container, []).append(eid)
        # What the scripts this call runs would do, step by step: a house rule
        # is about the act, whoever makes the call.
        rules = automation_writer.reach_rules()
        runs = [c for call in consequence.calls_for(
                    consequence.tool_kind(tool)[1], args)
                for c in rules.containers(
                    call["domain"], call["service"],
                    consequence.payload_entities(call["data"])[0])]
        for container in runs:
            steps = found["steps"].get(container)
            if steps:
                view.inner += own_work_area._own_steps({"actions": steps.get(
                    "sequence", steps.get("actions", steps.get("action")))})[0]
                runs += [c for c in rules.read(steps)["runs"] if c not in runs]
        view.unread += [f"{what} {why}" for what, domain, why in found["unread"]
                        if rules.covered(domain, view.protected)]
    resolved = consequence.resolve(tool, args, view)
    if exposed_only:
        # The voice floor's own module (`scripts/brain_exposed.py`, beside
        # the panel in the image as in the repo). Unread exposure fails
        # closed: an empty set refuses every entity.
        view.exposed = set()
        try:
            import sys  # noqa: PLC0415

            scripts = str(Path(__file__).resolve().parents[2] / "scripts")
            if scripts not in sys.path:
                sys.path.append(scripts)
            import brain_exposed  # noqa: PLC0415

            snap = brain_exposed.load()
            if snap is not None:
                view.exposed = {e["entity_id"] for e in resolved["entities"]
                                if brain_exposed.is_exposed(e["entity_id"],
                                                            snap)}
        except Exception as exc:  # noqa: BLE001
            log.debug("gate: exposure unreadable: %s", exc)
    for eid in [e["entity_id"] for e in resolved["entities"]][
            :40 if states else 0]:
        try:
            view.states[eid] = await ha_data.entity_state(eid) or {}
        except Exception:  # noqa: BLE001 — shown as could not read
            pass
    return view


async def _gate_decide(body: dict) -> dict:
    """One decision. Every path ends in `gate`'s vocabulary; none in allow
    by default."""
    gate.STATE["asked"] += 1
    tool = str(body.get("tool") or "")
    args = body.get("input") if isinstance(body.get("input"), dict) else {}
    channel = re.sub(r"[^a-z0-9_]", "", str(body.get("channel") or ""))[:32]
    words = [str(w)[:1200] for w in (body.get("words") or [])
             if isinstance(w, str)][-6:]
    if body.get("refused") == "own_options":
        # The hook has refused this one itself (`brain_own_options.py`) and
        # says so to have it counted with the rest.
        return gate._out("deny", "brAIn's own app options are a person's to "
                         "change", channel, "own_options")
    contract = body.get("contract") if isinstance(body.get("contract"),
                                                  dict) else None
    exposed_only = bool(body.get("exposed_only"))
    if not consequence.is_gated(tool, contract is not None):
        return {"verdict": "allow", "decision": "allow",
                "reason": "not an acting tool", "path": "not_gated"}
    # YOLO mode is the owner's opt-in to no restrictions at all: every
    # channel, before the floors, the house rules and any contract, with
    # no model asked and nothing cached (turning it off must bite at once).
    if yolo_mode():
        gate.STATE["yolo"] = gate.STATE.get("yolo", 0) + 1
        return gate._out("allow", "YOLO mode is on", channel, "yolo")
    # "Let brAIn act without asking" reaches the gate too, or the switch
    # would stop the CLI's prompts and leave this one asking: in the chat
    # and the terminal the model's judgement is not consulted while it is
    # on. Everything above the model still holds — the floors (protected,
    # the tripwire, voice exposure), the person's own house rules, and a
    # fix's contract — and a Discuss session's ask rules are the CLI's,
    # which an allow from here (the hook printing nothing) never reaches.
    # It rides in the cache key, so flipping it is not answered from before.
    if gate.minecraft_trusted_channel(channel):
        # A trusted grown-up's request from the game: the chat's rules,
        # decided in code, and a house change the chat would have asked
        # about waits in Today instead (`_gate_minecraft_trusted`).
        return await _gate_minecraft_trusted(body, tool, args, channel)
    if gate.minecraft_channel(channel):
        # A request from the game's chat: decided in code, never by the
        # model and never cached — in-world acts pass (the owner's policy;
        # the game's engine holds its own guards), anything else is refused.
        verdict, why = gate.minecraft_chat_verdict(tool, args)
        gate.STATE["minecraft"] = gate.STATE.get("minecraft", 0) + 1
        return gate._out(verdict, why, channel, "minecraft_chat")
    switch = gate.interactive(channel) and eff_skip_permissions()
    key = gate.cache_key(str(body.get("session_id") or ""), tool, args, words,
                         str((contract or {}).get("id") or "")
                         + ("|switch" if switch else ""))
    hit = gate.cached(key)
    if hit:
        return hit
    try:
        exposure = consequence.tool_kind(tool)[1] == gate.EXPOSURE_TOOL
        view = await asyncio.wait_for(
            _gate_view(tool, args, exposed_only,
                       states=not switch or exposure),
            GATE_TIMEOUT_S)
    except Exception as exc:  # noqa: BLE001 — undecided, never allow
        return gate.undecided(channel, f"could not read the house: "
                                       f"{type(exc).__name__}")
    cons = consequence.resolve(tool, args, view)
    floor = gate.floors(cons, channel, exposed_only) or gate.exposure_floor(
        cons, args, words, view.states)
    if floor:
        gate.STATE["floor"] += 1
        out = gate._out(floor[0], floor[1], channel, "floor")
        gate.remember(key, out)
        return out
    # The person's own standing rules, matched in code. They only ever
    # TIGHTEN what any path below decides (`house_rules.tighten`).
    stored = await asyncio.to_thread(house_rules.load)
    rule = house_rules.decide(cons, stored, _local_minute())
    if stored["error"] or cons["rooms_unread"]:
        key = ""            # what could not be read is asked again next time

    def ruled(verdict: str, why: str, path: str) -> dict:
        tighter, changed = house_rules.tighten(verdict, rule)
        if changed:
            gate.STATE["house_rule"] = gate.STATE.get("house_rule", 0) + 1
            return gate._out(tighter, rule[1], channel, "house_rule")
        return gate._out(verdict, why, channel, path)

    if contract is not None:
        gate.STATE["contract"] += 1
        verdict, why = gate.contract_verdict(tool, args, contract)
        out = ruled(verdict, why, "contract")
        gate.remember(key, out)
        return out
    if rule and rule[0] == "deny":
        out = ruled("allow", "", "house_rule")
        gate.remember(key, out)
        return out
    fast = consequence.fast_path(cons, words)
    if fast and not rule:
        gate.STATE["fast_path"] += 1
        out = gate._out("allow", fast, channel, "fast_path")
        gate.remember(key, out)
        return out
    if switch:
        gate.STATE["switch"] = gate.STATE.get("switch", 0) + 1
        out = ruled("allow", "\"Let brAIn act without asking\" is on",
                    "switch")
        gate.remember(key, out)
        return out
    if not engine.get_auth():
        return gate.undecided(channel, "there is no Claude credential")
    if not gate.interactive(channel):
        # An unattended run answers to the budget like every scheduled one.
        try:
            if usage_store.budget_state(settings_store.load())["blocked"]:
                return gate.undecided(channel, "the usage budget is spent")
        except Exception:  # noqa: BLE001 — a budget that cannot be read
            pass
    gate.STATE["model"] += 1
    try:
        # The one engine run that takes NO seat on the run queue, and the
        # reason is the queue: a gate question is asked from INSIDE a run
        # (a fix's tool call), and that run already holds a seat — three
        # seated fixes each waiting on a gate that needs a fourth seat is a
        # deadlock the timeout would answer as "undecided", which refuses.
        # It is a small, tool-less, capped turn, `doctor`'s exception.
        result = await asyncio.wait_for(asyncio.to_thread(
            engine.run_claude, gate.build_prompt(words, cons),
            gate.GATE_SYSTEM, "", GATE_TIMEOUT_S, 4, "gate",
            job="gate", schema=gate.GATE_SCHEMA), GATE_TIMEOUT_S + 5)
    except Exception as exc:  # noqa: BLE001 — undecided, never allow
        return gate.undecided(channel, type(exc).__name__)
    if not result.get("ok"):
        return gate.undecided(channel, "the gate's run failed")
    verdict, why = gate.parse(result.get("text") or "", result.get("data"))
    out = ruled(verdict, why, "model")
    gate.remember(key, out)
    return out


async def _gate_minecraft_trusted(body: dict, tool: str, args: dict,
                                  channel: str) -> dict:
    """A gated call on the `minecraft_trusted` channel: a grown-up with "Can
    ask for anything" asking in the game. Never the model, never cached.

    Every Minecraft tool passes (full control of the server is what the
    toggle grants). Anything else meets the chat's own order: the floors
    (tripwire, protected entities), then the person's house rules, then
    "Let brAIn act without asking" — on, it acts; off, the chat would have
    shown an approval card, and here that is a question in brAIn › Today
    and on the phone (`minecraft_approvals`), with the run told the exact
    sentence to say back in the game."""
    gate.STATE["minecraft_trusted"] = gate.STATE.get("minecraft_trusted", 0) + 1
    if gate.minecraft_tool(tool):
        return gate._out("allow", "a grown-up who can ask for anything, in the game",
                         channel, "minecraft_trusted")
    try:
        view = await asyncio.wait_for(_gate_view(tool, args, False, states=False),
                                      GATE_TIMEOUT_S)
    except Exception as exc:  # noqa: BLE001 — undecided, never allow
        return gate.undecided(channel, f"could not read the house: "
                                       f"{type(exc).__name__}")
    cons = consequence.resolve(tool, args, view)
    floor = gate.floors(cons, channel, False)
    if floor:
        gate.STATE["floor"] += 1
        return gate._out(floor[0], floor[1], channel, "floor")
    rule = house_rules.decide(cons, await asyncio.to_thread(house_rules.load),
                              _local_minute())
    switch = eff_skip_permissions()
    verdict, changed = house_rules.tighten("allow" if switch else "ask", rule)
    if verdict == "allow":
        gate.STATE["switch"] = gate.STATE.get("switch", 0) + 1
        return gate._out("allow", "\"Let brAIn act without asking\" is on",
                         channel, "switch")
    if verdict == "deny":
        return gate._out("deny", rule[1] if changed and rule else "refused",
                         channel, "house_rule")
    said = await _minecraft_approval_file(tool, args, body.get("speaker"))
    return gate._out("deny", gate.approval_reason(said), channel, "minecraft_approval")


_MC_APPROVAL_TASKS: set = set()


def _clean_speaker(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    player = str(raw.get("player") or "")
    person = " ".join(str(raw.get("person") or "").split())[:40]
    if not re.fullmatch(r"[A-Za-z0-9_.*]{1,17}", player):
        player = ""
    return {"player": player, "person": person}


async def _minecraft_approval_file(tool: str, args: dict, speaker) -> str:
    """File one approval (or find the one already waiting for this exact
    call) and send it to the phone. Returns the sentence for the game."""
    who = _clean_speaker(speaker)
    now = time.time()
    service, _sev = _findings_notify_target()
    said = minecraft_approvals.line("sent_phone" if service else "sent_today")

    def store() -> dict | None:
        for row in findings_store.list_all():
            if minecraft_approvals.same_call(row, tool, args, who["player"]) \
                    and not minecraft_approvals.expired(row, now):
                return None
        row = minecraft_approvals.as_row(tool, args, who, now,
                                         personality.assistant_name(),
                                         _FACTS_CTX.get("devices"))
        filed = findings_store.add_case(row, when=now)
        if filed:
            ask = filed.get("minecraft_approval") or {}
            minecraft_approvals.record({
                "ts": filed.get("ts"), "person": ask.get("person"),
                "player": ask.get("player"), "what": ask.get("what"),
                "status": "waiting", "asked_at": ask.get("asked_at")})
        return filed

    try:
        filed = await asyncio.to_thread(store)
    except Exception as exc:  # noqa: BLE001 — refused either way; said why in the log
        log.warning("could not file a Minecraft approval: %s", exc)
        return minecraft_approvals.rules.CANNED["error"]
    if filed and service:
        task = asyncio.get_running_loop().create_task(notify_area._send_notification(
            [filed], message=(f"{filed['minecraft_approval']['person']} asked in Minecraft",
                              f"{filed['minecraft_approval']['what']} — approve or deny."),
            # A yes or no is asked of the chosen phone alone.
            kind="approval", service=service))
        _MC_APPROVAL_TASKS.add(task)
        task.add_done_callback(_MC_APPROVAL_TASKS.discard)
    return said


async def _minecraft_tell(player: str, text: str) -> bool:
    """A line from the companion to one player in the game, under the
    house's name for brAIn. Best effort: the game may be gone."""
    import ha_data  # noqa: PLC0415 — deferred, as everywhere in this module
    if not player:
        return False
    rules = minecraft_approvals.rules
    try:
        settings = await asyncio.to_thread(minecraft_companion.load)
        name = await asyncio.to_thread(rules.persona_name, minecraft_companion.SHARED_DIR)
        await ha_data.call_with_response("bruh_minecraft", "companion_say", {
            "to": [player], "message": text[:640], "name": name,
            "colour": settings.get("colour") or rules.DEFAULT_COLOUR,
            "chime": False, "by": "brAIn"}, 15)
    except Exception as exc:  # noqa: BLE001 — a game that went away
        log.debug("could not tell a player how an approval ended: %s", exc)
        return False
    return True


async def _minecraft_approval_end(finding: dict, outcome: str) -> None:
    """Say how it ended in the game and keep the record."""
    ask = finding.get("minecraft_approval") or {}
    what = str(ask.get("what") or "that")
    await _minecraft_tell(str(ask.get("player") or ""),
                          minecraft_approvals.line(outcome, what))
    try:
        await asyncio.to_thread(minecraft_approvals.record, {
            "ts": finding.get("ts"), "person": ask.get("person"),
            "player": ask.get("player"), "what": what, "status": outcome,
            "asked_at": ask.get("asked_at"), "ended_at": int(time.time())})
    except OSError as exc:
        log.debug("could not record a Minecraft approval: %s", exc)


async def _end_minecraft_approval(finding: dict, spec: dict,
                                  note: str) -> tuple[dict, str]:
    """Approve runs exactly the call that was asked for, and the game hears
    "Done"; any other answer — or an hour without one — is "not approved".
    No memory line: an approval is not a fact about the house."""
    ask = finding.get("minecraft_approval") or {}
    if minecraft_approvals.expired(finding, time.time()):
        outcome = "expired"
    elif spec.get("label") == "accepted":
        ok = await asyncio.to_thread(minecraft_approvals.run_call,
                                     str(ask.get("tool") or ""),
                                     ask.get("input") if isinstance(ask.get("input"), dict)
                                     else {})
        outcome = "done" if ok else "failed"
        log.info("minecraft approval: %s", "carried out" if ok else "did not work")
    else:
        outcome = "denied"

    def settle() -> dict:
        findings_store.settle_and_clear(finding["ts"], spec.get("kind") or "ignored",
                                        note=note, said_by=status_area._note_by())
        return findings_area._findings_payload()

    payload = await asyncio.to_thread(settle)
    await _minecraft_approval_end(finding, outcome)
    return payload, ""


async def _expire_minecraft_approvals(now: float | None = None) -> int:
    """Approvals nobody answered within the hour: off the list, and the
    person in the game told. Returns how many."""
    now = time.time() if now is None else now
    rows = [r for r in await asyncio.to_thread(findings_store.list_all)
            if minecraft_approvals.expired(r, now)]
    for row in rows:
        await asyncio.to_thread(findings_store.settle_and_clear, row["ts"],
                                "not_applicable")
        await _minecraft_approval_end(row, "expired")
    return len(rows)


def _local_minute(now: float | None = None) -> int:
    local = _local_now(time.time() if now is None else now)
    return local.hour * 60 + local.minute


# -- house rules (written once, compiled once, matched in code) -------------

HOUSE_RULES_TIMEOUT_S = 90


async def h_house_rules(request: web.Request) -> web.Response:
    data = await asyncio.to_thread(house_rules.load)
    return web.json_response(data)


async def h_house_rules_save(request: web.Request) -> web.Response:
    """Save the sentences and compile any that changed. A press: it needs a
    credential and skips the budget, as every pressed run does. A person's
    press only: the list says what the household asked for."""
    person_only(request, RULES_PERSON_ONLY)
    body = await _json_body(request)
    try:
        texts = house_rules.clean_rules(body.get("rules"))
    except ValueError as exc:
        raise web.HTTPBadRequest(text=_exc_text(exc))
    stored = await asyncio.to_thread(house_rules.load)
    known = {r["text"]: r for r in stored["rules"] if r.get("compiled")}
    if any(t not in known for t in texts) and not engine.get_auth():
        raise web.HTTPBadRequest(text="connect your Claude account first — "
                                      "a new rule is compiled by Claude once")
    rows = []
    for text in texts:
        if text in known:
            rows.append({"text": text, "compiled": known[text]["compiled"],
                         "error": ""})
            continue
        result = await _claude(
            engine.run_claude, house_rules.compile_prompt(text),
            house_rules.COMPILE_SYSTEM, "", HOUSE_RULES_TIMEOUT_S, 4,
            "gate", job="house_rules", schema=house_rules.RULE_SCHEMA,
            priority=run_queue.PRESS)
        raw = result.get("data") if result.get("ok") else None
        if raw is None and result.get("ok"):
            match = re.search(r"\{.*\}", str(result.get("text") or ""), re.S)
            try:
                raw = json.loads(match.group(0)) if match else None
            except ValueError:
                raw = None
        matcher, why = house_rules.clean_compiled(raw)
        if not result.get("ok"):
            why = "the compile run failed — try saving again"
        rows.append({"text": text, "compiled": matcher, "error": why})
    try:
        await asyncio.to_thread(house_rules.save, rows, texts)
    except OSError as exc:
        raise web.HTTPInternalServerError(text=f"could not save: {_exc_text(exc)}")
    gate._CACHE.clear()          # a verdict cached before the rule is stale
    return web.json_response(await asyncio.to_thread(house_rules.load))


async def h_gate(request: web.Request) -> web.Response:
    """The action gate's door — the hook posts here before an acting tool."""
    body = await _json_body(request)
    try:
        out = await _gate_decide(body)
    except Exception as exc:  # noqa: BLE001 — undecided, never allow
        log.warning("action gate failed: %s", exc)
        out = gate.undecided(str(body.get("channel") or ""),
                             type(exc).__name__)
    return web.json_response(out)


# -- the tripwire -----------------------------------------------------------

async def h_security_tripwire(request: web.Request) -> web.Response:
    """The MCP server reports a refused call on a tripwire entity. Filed
    by code, announced like the safety lane, no gate and no model."""
    body = await _json_body(request)
    entity = str(body.get("entity") or "").strip().lower()[:255]
    if entity not in set(await asyncio.to_thread(security.honeytoken_ids)):
        # Only a real tripwire files a case: a report about anything else
        # is not one this route is for.
        raise web.HTTPBadRequest(text="that is not a tripwire entity")
    now = time.time()
    local = _local_now(now)
    clock = numfmt.house_clock(local.hour, local.minute, local.strftime(":%S"))
    stamp = f"{local:%a} {local.day} {local:%b}, {clock}"
    row = security.case_row(entity, str(body.get("call") or "")[:120],
                            str(body.get("channel") or "")[:32],
                            str(body.get("run_id") or "")[:64], now, stamp)
    security.note_trip(entity, now)
    try:
        filed = await asyncio.to_thread(findings_store.add_case, row, when=now)
    except OSError as exc:
        log.warning("tripwire: %s (its card could not be written: %s)",
                    row["text"], exc)
        await signals_in_area._safety_unfiled(row, now)
        return web.json_response({"filed": False})
    if filed is None:
        security.STATE["repeats"] += 1
        return web.json_response({"filed": False})
    log.warning("tripwire: %s", filed["text"])
    await signals_in_area._tell_now(filed)
    return web.json_response({"filed": True, "ts": filed["ts"]})


async def h_security_state(request: web.Request) -> web.Response:
    return web.json_response({"tripwire": security.diagnostics(),
                              "entities": await asyncio.to_thread(
                                  security.honeytoken_ids)})


async def h_security_honeytoken(request: web.Request) -> web.Response:
    """Make brAIn's own tripwire entity, on a press. Idempotent: a second
    press with one already made answers with it rather than another."""
    import aiohttp  # noqa: PLC0415
    import ha_data  # noqa: PLC0415

    existing = await asyncio.to_thread(security.read_file)
    if existing["created"]:
        entities = await asyncio.to_thread(security.publish, existing["created"])
        return web.json_response({"created": False, "entities": entities})
    try:
        async with aiohttp.ClientSession() as session:
            answer = await ha_data._ws_calls(session, [{
                "type": "input_boolean/create",
                "name": security.HONEYTOKEN_NAME, "icon": "mdi:shield-alert"}])
    except Exception as exc:  # noqa: BLE001
        raise web.HTTPBadGateway(text=f"Home Assistant would not create it: "
                                      f"{_exc_text(exc)}")
    first = answer[0] if answer else {}
    result = first.get("result") if isinstance(first, dict) else None
    if not (isinstance(first, dict) and first.get("ok")
            and isinstance(result, dict) and result.get("id")):
        raise web.HTTPBadGateway(text="Home Assistant would not create it: "
                                      + str((first or {}).get("error") or ""))
    # The id Core MINTED, never the slug of the name (`IDManager`'s `_2`).
    entity = f"input_boolean.{result['id']}"
    created = [{"entity_id": entity, "item_id": result["id"]}]
    entities = await asyncio.to_thread(security.publish, created)
    log.info("tripwire entity created: %s", entity)
    return web.json_response({"created": True, "entities": entities})


def _acting_diagnostics() -> dict:
    """What can silently stop in this block, in numbers. Never raises."""
    try:
        rules = house_rules.load()
        return {"interventions": interventions.summary(),
                "followup": {k: v for k, v in changes_area.FOLLOWUP_STATE.items()},
                "gate": gate.diagnostics(),
                "tripwire": security.diagnostics(),
                "house_rules": {
                    "rules": len(rules["rules"]),
                    "compiled": sum(1 for r in rules["rules"]
                                    if r.get("compiled")),
                    "not_compiled": [r["text"] for r in rules["rules"]
                                     if not r.get("compiled")][:5],
                    "error": rules["error"]}}
    except Exception as exc:  # noqa: BLE001 — a row about the row
        return {"error": str(exc)[:200]}


def routes(app: web.Application) -> None:
    app.router.add_post("/api/gate", h_gate)
    app.router.add_post("/api/security/tripwire", h_security_tripwire)
    app.router.add_get("/api/security", h_security_state)
    app.router.add_post("/api/security/honeytoken", h_security_honeytoken)
    app.router.add_get("/api/house-rules", h_house_rules)
    app.router.add_post("/api/house-rules", h_house_rules_save)
