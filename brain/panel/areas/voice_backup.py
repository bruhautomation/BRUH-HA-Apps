"""⚙ › Chat & terminal › Backup voice: a second text-to-speech engine for an
Assist pipeline whose own one cannot speak.

Home Assistant's half does it all (`custom_components/brain/voice_backup.py`,
`tts.py`): what is on is kept there, so it holds while this app is stopped.
This passes the page's question and its press on, as one websocket command.
"""
from __future__ import annotations

from aiohttp import web

from areas.common import _json_body


async def _ask(**fields) -> dict:
    """{ok, result, error} from the integration. Never raises."""
    import aiohttp  # noqa: PLC0415 — deferred, as every route that needs it

    import ha_data  # noqa: PLC0415
    try:
        async with aiohttp.ClientSession() as session:
            return (await ha_data._ws_calls(
                session, [{"type": "brain/voice_backup", **fields}]))[0]
    except Exception as exc:  # noqa: BLE001 — said on the page
        return {"ok": False, "result": None, "error": str(exc)}


async def h_voice_backup(request: web.Request) -> web.Response:
    """Each assistant that speaks, its voice, and what could stand in. None
    at all where Home Assistant does not answer or runs an integration that
    has no such command yet: the page then offers nothing."""
    got = await _ask()
    result = got.get("result") if got.get("ok") else None
    return web.json_response(
        result if isinstance(result, dict) else {"pipelines": []})


async def h_voice_backup_set(request: web.Request) -> web.Response:
    """POST {pipeline, backup}: put that engine behind the assistant's voice,
    or none with an empty ``backup``. Only ever a person's press."""
    body = await _json_body(request)
    pipeline, backup = body.get("pipeline"), body.get("backup") or ""
    if not isinstance(pipeline, str) or not pipeline or not isinstance(backup, str):
        raise web.HTTPBadRequest(text="send {pipeline, backup} as text")
    got = await _ask(action="on" if backup else "off", pipeline=pipeline,
                     **({"backup": backup} if backup else {}))
    if not got.get("ok"):
        raise web.HTTPBadGateway(
            text=str(got.get("error") or "Home Assistant did not answer"))
    return web.json_response(got["result"])


def routes(app: web.Application) -> None:
    app.router.add_get("/api/voice-backup", h_voice_backup)
    app.router.add_post("/api/voice-backup", h_voice_backup_set)
