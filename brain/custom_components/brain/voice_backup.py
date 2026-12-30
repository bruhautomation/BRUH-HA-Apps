"""Which Assist pipelines have a second voice, and putting one on or off.

brAIn joins a pipeline as its conversation agent and has no other part in it:
the pipeline, its engines and its voice are the household's. This is the one
thing here that changes a pipeline, and only from a press in brAIn's settings
(`brain/voice_backup`, an administrator's command): the pipeline's
text-to-speech engine becomes brAIn's voice with a backup (`tts.py`), which
speaks through the engine the pipeline had. Its language and its voice stay as
they are, so taking the backup off again is putting that engine's name back.

What is on is kept in Home Assistant's storage, not on `/config`: it has to be
there while brAIn is stopped, or the pipeline has no engine at all.
"""

from __future__ import annotations

import logging
import sys

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.const import Platform
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

STORE_KEY = f"{DOMAIN}.voice_backup"
# In hass.data[DOMAIN]; the underscore keeps them from reading as agents.
ROWS = "_voice_backup"
ADD = "_voice_add"
OWNER = "_voice_entry"


async def load(hass) -> dict:
    """{pipeline id: {first, second, name, languages, options}}."""
    data = hass.data.setdefault(DOMAIN, {})
    if ROWS not in data:
        kept = await Store(hass, 1, STORE_KEY).async_load() or {}
        data.setdefault(ROWS, dict(kept.get("pipelines") or {}))
    return data[ROWS]


async def _save(hass) -> None:
    await Store(hass, 1, STORE_KEY).async_save(
        {"pipelines": hass.data[DOMAIN][ROWS]})


def _ref(hass, engine: str) -> str:
    """An engine as it is stored: by its registry id, which a rename does
    not change, where it has one."""
    entry = er.async_get(hass).async_get(engine)
    return entry.id if entry else engine


def engine_now(hass, ref: str) -> str:
    """The engine a stored `ref` is called today."""
    entry = er.async_get(hass).entities.get_entry(ref)
    return entry.entity_id if entry else ref


def called(hass, row: dict, which: str) -> str:
    """The engine a row stores as ``first`` or ``second``, for a person to
    read. One that was deleted leaves only its registry id, which says
    nothing to anybody, so it goes by the name it had."""
    engine = engine_now(hass, row.get(which) or "")
    if hass.states.get(engine) or er.async_get(hass).async_get(engine) \
            or engine in _older_engines(hass):
        return _name(hass, engine)
    return f"{row.get(f'{which}_name') or 'A voice'} (no longer in Home Assistant)"


def voice_id(hass, pipeline: str) -> str | None:
    """The entity id of brAIn's voice for a pipeline."""
    return er.async_get(hass).async_get_entity_id(
        "tts", DOMAIN, f"voice_backup_{pipeline}")


def _parts(hass):
    """(tts, assist_pipeline) where both are running, else None. Neither is
    a dependency: a house without voice has nothing to set up."""
    if not {"tts", "assist_pipeline"} <= set(hass.config.components):
        return None
    # Both are loaded by now, so they are looked up rather than imported: an
    # import makes hassfest ask for them in the manifest.
    tts = sys.modules.get("homeassistant.components.tts")
    pipeline = sys.modules.get("homeassistant.components.assist_pipeline")
    return (tts, pipeline) if tts and pipeline else None


# ---------------------------------------------------------------------------
# The platform: loaded only in a house that uses it
# ---------------------------------------------------------------------------


async def async_claim(hass, entry) -> list:
    """The platforms `entry` sets up for this: TTS where a pipeline has a
    backup and no other agent has them already."""
    if not await load(hass) or hass.data[DOMAIN].get(OWNER):
        return []
    hass.data[DOMAIN][OWNER] = entry.entry_id
    return [Platform.TTS]


async def _start(hass) -> None:
    """Load the platform while Home Assistant runs, for the first backup."""
    if hass.data[DOMAIN].get(ADD) and hass.data[DOMAIN].get(OWNER):
        return
    from . import ENTRY_TYPE_INSIGHT, entry_type

    entry = next((e for e in hass.config_entries.async_entries(DOMAIN)
                  if e.entry_id in hass.data[DOMAIN]
                  and entry_type(e) != ENTRY_TYPE_INSIGHT), None)
    if entry is None:
        raise HomeAssistantError("brAIn has no agent running in Home Assistant.")
    hass.data[DOMAIN][OWNER] = entry.entry_id
    try:
        await hass.config_entries.async_forward_entry_setups(entry, [Platform.TTS])
    except Exception:
        hass.data[DOMAIN].pop(OWNER, None)
        raise
    hass.data[DOMAIN][f"{entry.entry_id}_platforms"].append(Platform.TTS)


def let_go(hass, entry) -> None:
    """`entry` is unloading."""
    if hass.data[DOMAIN].get(OWNER) == entry.entry_id:
        hass.data[DOMAIN].pop(OWNER, None)
        hass.data[DOMAIN].pop(ADD, None)


async def async_leave(hass, others: list) -> None:
    """The agent that had the voices is gone, or switched off. Another agent
    takes them as it comes up (`async_claim`), so one that is running is
    reloaded; with none, every pipeline gets its own engine back, or it
    would be left with one that is not there and no voice at all."""
    rows = await load(hass)
    if not rows or hass.data[DOMAIN].get(OWNER):
        return
    if any(e.state.value == "setup_in_progress" for e in others):
        return
    for heir in others:
        if heir.state.value == "loaded":
            await hass.config_entries.async_reload(heir.entry_id)
        if hass.data[DOMAIN].get(OWNER):
            return
    for pipeline in list(rows):
        await async_off(hass, pipeline)


# ---------------------------------------------------------------------------
# On, off, and what there is
# ---------------------------------------------------------------------------


def _name(hass, engine: str) -> str:
    state = hass.states.get(engine)
    if state and state.name:
        return state.name
    entry = er.async_get(hass).async_get(engine)
    return (entry and (entry.name or entry.original_name)) or engine


def _older_engines(hass) -> list[str]:
    """The engines that are no entity, only a name."""
    from homeassistant.components import tts

    manager = hass.data.get(getattr(tts, "DATA_TTS_MANAGER", "tts_manager"))
    return [name for name, provider in (getattr(manager, "providers", None) or {}).items()
            if not getattr(provider, "has_entity", False)]


def _engines(hass) -> list[str]:
    """Every engine in the house but brAIn's own voices, which would be a
    voice speaking through itself."""
    ours = {e.entity_id for e in er.async_get(hass).entities.values()
            if e.platform == DOMAIN and e.domain == "tts"}
    found = [s.entity_id for s in hass.states.async_all("tts")
             if s.entity_id not in ours]
    return found + _older_engines(hass)


def _choices(hass, tts, first: str, language: str | None) -> list[str]:
    """What could stand behind `first`: the other engines that speak the
    pipeline's language."""
    from .tts import language_for

    out = []
    for engine in _engines(hass):
        one = tts.get_engine_instance(hass, engine)
        if engine != first and one is not None \
                and (not language or language_for(hass, one, language)):
            out.append(engine)
    return out


async def overview(hass) -> dict:
    """Every pipeline that speaks, what speaks for it, and what could."""
    parts = _parts(hass)
    if parts is None:
        return {"pipelines": []}
    tts, assist = parts
    rows = await load(hass)
    preferred = assist.async_get_pipeline(hass).id
    found = {p.id: p for p in assist.async_get_pipelines(hass)}
    for pid in [p for p in rows if p not in found]:
        await _forget(hass, pid)  # the assistant was deleted
    out = []
    for pid, pipeline in sorted(found.items(), key=lambda i: i[0] != preferred):
        if not pipeline.tts_engine:
            continue
        ours = voice_id(hass, pid)
        row = rows.get(pid) if ours and pipeline.tts_engine == ours else None
        first = engine_now(hass, row["first"]) if row else pipeline.tts_engine
        second = engine_now(hass, row["second"]) if row else ""
        state = hass.states.get(ours) if row else None
        said = state.attributes if state else {}
        out.append({
            "id": pid, "name": pipeline.name, "preferred": pid == preferred,
            "voice": {"id": first, "name": called(hass, row, "first") if row
                      else _name(hass, first)},
            "backup": {"id": second, "name": called(hass, row, "second")} if row else None,
            "choices": [{"id": e, "name": _name(hass, e)} for e in
                        _choices(hass, tts, first, pipeline.tts_language)],
            "since": said.get("backup_since") or 0,
            "why": said.get("backup_why") or "",
        })
    return {"pipelines": out}


async def async_on(hass, pipeline_id: str, second: str) -> None:
    """Put `second` behind a pipeline's voice."""
    parts = _parts(hass)
    if parts is None:
        raise HomeAssistantError("Home Assistant has no voice assistant set up.")
    tts, assist = parts
    pipeline = next((p for p in assist.async_get_pipelines(hass)
                     if p.id == pipeline_id), None)
    if pipeline is None or not pipeline.tts_engine:
        raise HomeAssistantError("That assistant is not there, or has no voice.")
    rows = await load(hass)
    ours = voice_id(hass, pipeline_id)
    already = rows.get(pipeline_id) if ours and pipeline.tts_engine == ours else None
    first = engine_now(hass, already["first"]) if already else pipeline.tts_engine
    if second not in _choices(hass, tts, first, pipeline.tts_language):
        raise HomeAssistantError(
            f"{_name(hass, second)} cannot stand in for {_name(hass, first)}.")
    if already:
        # The voice reads this row each time it speaks.
        already.update(second=_ref(hass, second), second_name=_name(hass, second))
        await _save(hass)
        return
    speaks = tts.get_engine_instance(hass, first)
    if speaks is None:
        raise HomeAssistantError(f"{_name(hass, first)} is not running.")
    if pipeline_id in rows:  # an engine picked by hand since: start over
        await _forget(hass, pipeline_id)
    row = {"first": _ref(hass, first), "second": _ref(hass, second),
           "first_id": first, "first_name": _name(hass, first), "second_name": _name(hass, second),
           "name": pipeline.name,
           "languages": list(speaks.supported_languages or []),
           "options": list(speaks.supported_options or [])}
    await _start(hass)
    rows[pipeline_id] = row
    try:
        from .tts import BackedVoice

        added = hass.data[DOMAIN][ADD]([BackedVoice(pipeline_id, row)])
        if added is not None:
            await added
        ours = await _wait_for(hass, pipeline_id, tts)
        await _save(hass)
        await assist.async_update_pipeline(hass, pipeline, tts_engine=ours)
    except Exception:
        await _forget(hass, pipeline_id)
        raise


async def _wait_for(hass, pipeline_id: str, tts) -> str:
    """brAIn's new voice, once Home Assistant can speak through it."""
    import asyncio

    for _ in range(50):
        ours = voice_id(hass, pipeline_id)
        if ours and tts.get_engine_instance(hass, ours) is not None:
            return ours
        await asyncio.sleep(0.1)
    raise HomeAssistantError("Home Assistant did not add the voice.")


async def async_off(hass, pipeline_id: str) -> None:
    """Take the backup away: the pipeline speaks through its own engine. One
    whose engine somebody changed since keeps what they chose."""
    row = (await load(hass)).get(pipeline_id)
    if row is None:
        return
    parts = _parts(hass)
    if parts is not None:
        _tts, assist = parts
        ours = voice_id(hass, pipeline_id)
        for pipeline in assist.async_get_pipelines(hass):
            if pipeline.id == pipeline_id and ours and pipeline.tts_engine == ours:
                first = engine_now(hass, row["first"])
                if "." not in first and row.get("first_id"):
                    first = row["first_id"]  # deleted since: by the name it had
                await assist.async_update_pipeline(
                    hass, pipeline, tts_engine=first)
    await _forget(hass, pipeline_id)


async def _forget(hass, pipeline_id: str) -> None:
    (await load(hass)).pop(pipeline_id, None)
    ours = voice_id(hass, pipeline_id)
    if ours:
        er.async_get(hass).async_remove(ours)
    await _save(hass)


@websocket_api.websocket_command({
    vol.Required("type"): "brain/voice_backup",
    vol.Optional("action", default="list"): vol.In(("list", "on", "off")),
    vol.Optional("pipeline", default=""): str,
    vol.Optional("backup", default=""): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_voice_backup(hass, connection, msg) -> None:
    """What brAIn's settings page shows and presses."""
    try:
        if msg["action"] == "on":
            await async_on(hass, msg["pipeline"], msg["backup"])
        elif msg["action"] == "off":
            await async_off(hass, msg["pipeline"])
        connection.send_result(msg["id"], await overview(hass))
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "home_assistant_error", str(err))


def async_register(hass) -> None:
    if not hass.data[DOMAIN].get("_voice_ws"):
        hass.data[DOMAIN]["_voice_ws"] = True
        websocket_api.async_register_command(hass, ws_voice_backup)
