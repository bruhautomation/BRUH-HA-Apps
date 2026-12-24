#!/usr/bin/env python3
"""Watches /config/.bruh_bambu/requests/ for JSON request files written by the
companion integration, forwards each to the panel, and writes the answer back
to /config/.bruh_bambu/responses/<id>.json.

Everything is forwarded rather than handled. The panel owns the printers —
one MQTT session each, the upload, the jobs — and a second process holding
its own session would be a second answer to "what is this printer doing".

The panel's own sentence is what comes back: "Workshop X1C is already
printing" in an automation trace is a fixable mistake, and `HTTP 409` is a
mystery.
"""
from __future__ import annotations

import asyncio
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SHARED = Path(os.environ.get("BAMBU_SHARED", "/config/.bruh_bambu"))
REQ_DIR = SHARED / "requests"
RES_DIR = SHARED / "responses"
PANEL_URL = f"http://127.0.0.1:{os.environ.get('BAMBU_PANEL_PORT', '8093')}"
POLL_INTERVAL = 0.4
_TASKS: set = set()
# A print that has to be sliced first is minutes of CPU; the panel waits
# up to its own ceiling and the forward waits a little longer than that.
PRINT_WAIT_S = 900
# Most parts build in seconds; brAIn waits 120 for the answer.
BUILD_WAIT_S = 90
TIMEOUT = PRINT_WAIT_S + 60
# A running bridge takes a request within a second, so one older than this
# was written while the add-on was stopped. It is refused, never carried out:
# a print, a nozzle temperature or G-code asked for hours ago is not wanted
# now. The integration withdraws its own after a minute; this is for one from
# before it did, and for Home Assistant stopping in between.
MAX_AGE_S = 120


def _command(action: str, **fixed):
    def build(p: dict):
        body = {"printer": p.get("printer", ""), "action": action, **fixed}
        for key in ("value", "target"):
            if key in p:
                body[key] = p[key]
        return "POST", "/api/printer/command", body
    return build


def _with_wait(path: str):
    def build(p: dict):
        return "POST", path, {**p, "wait": p.get("wait", PRINT_WAIT_S)}
    return build


def _part_path(p: dict, tail: str = "") -> str:
    """A part's route: by id or by the name somebody said, quoted for a path."""
    return "/api/design/parts/" + urllib.parse.quote(str(p.get("part") or ""), safe="") + tail


def _design_part(p: dict):
    """A new part from a description, or the next message to one.

    Answered as soon as the turn has started: brAIn takes minutes to design
    and build, and the caller asks `design_status` afterwards.
    """
    if p.get("part"):
        return "POST", _part_path(p, "/message"), {
            "text": p.get("message") or p.get("description") or ""}
    return "POST", "/api/design/parts", {"name": p.get("name") or "New part",
                                         "message": p.get("description") or ""}


def _add_part(p: dict):
    """A finished design script; answered once it has built, or after a wait
    a caller can sit through, and then design_status says the rest."""
    return "POST", "/api/design/script", {
        "wait": BUILD_WAIT_S, **{k: p[k] for k in ("script", "name", "part", "summary") if p.get(k)}}


def _design_status(p: dict):
    if p.get("part"):
        return "GET", _part_path(p), None
    return "GET", "/api/design/parts?brief=1", None


def _print_part(p: dict):
    settings = dict(p.get("settings") or {}) if isinstance(p.get("settings"), dict) else {}
    if p.get("copies") is not None:
        settings["copies"] = p["copies"]
    body = {"print_settings": settings, "timelapse": bool(p.get("timelapse")),
            # Started, not finished: a slice is minutes, and design_status
            # says how the print is going.
            "wait": p.get("wait", 0)}
    for key in ("version", "printer", "plate_clear"):
        if p.get(key) not in (None, ""):
            body[key] = p[key]
    if p.get("slot") not in (None, ""):
        body["slot"] = p["slot"]
    return "POST", _part_path(p, "/print"), body


ROUTES = {
    "get_status": lambda p: ("GET", "/api/state", None),
    "list_files": lambda p: ("GET", "/api/files?profiles=1", None),
    "printer_files": lambda p: (
        "GET", "/api/printer/storage?" + urllib.parse.urlencode(
            {"printer": p.get("printer", "")}), None),
    "print_file": _with_wait("/api/print"),
    "slice_file": _with_wait("/api/slice"),
    "pause_print": _command("pause"),
    "resume_print": _command("resume"),
    "stop_print": _command("stop"),
    "set_speed": _command("speed"),
    "set_light": _command("light"),
    "set_temperature": _command("temperature"),
    "send_gcode": _command("gcode"),
    "open_in_studio": lambda p: ("POST", "/api/studio/open", {"file": p.get("file", "")}),
    "import_url": _with_wait("/api/import"),
    "reconnect": _command("reconnect"),
    "refresh": _command("refresh"),
    "find_printers": lambda p: ("POST", "/api/printers/scan",
                                {"subnet": p.get("subnet", ""), "wait": 120}),
    "design_part": _design_part,
    "add_part": _add_part,
    "design_status": _design_status,
    "print_part": _print_part,
    # Print failure detection.
    "check_print": lambda p: ("POST", "/api/watch/action",
                              {"printer": p.get("printer", ""), "action": "check"}),
    # A waiting print that is started may be sliced first (PRINT_WAIT_S).
    "print_alert_action": lambda p: ("POST", "/api/watch/action", {
        "printer": p.get("printer", ""), "action": p.get("action", ""),
        "alert": p.get("alert", ""), "wait": PRINT_WAIT_S}),
    "set_failure_detection": lambda p: ("POST", "/api/watch/settings", {
        k: p[k] for k in ("printer", "enabled", "mode", "sensitivity", "light", "plate", "notify")
        if k in p}),
}

# The fields a service call carries under the names people use, renamed to
# the panel's: `speed: sport` and `on: true` read better in YAML than
# `value:`, and the panel has one command route.
RENAME = {"set_speed": {"speed": "value"}, "set_light": {"on": "value"},
          "set_temperature": {"temperature": "value"}, "send_gcode": {"gcode": "value"}}


def _log(message: str) -> None:
    print(f"[ha-bridge {time.strftime('%H:%M:%S')}] {message}", flush=True)


def _write_response(request_id: str, payload: dict) -> None:
    tmp = RES_DIR / f".{request_id}.tmp"
    tmp.write_text(json.dumps(payload))
    tmp.replace(RES_DIR / f"{request_id}.json")


def _detection(watch) -> dict | None:
    """Failure detection, trimmed to what a caller deciding what to do reads."""
    if not isinstance(watch, dict):
        return None
    alert = watch.get("alert") if isinstance(watch.get("alert"), dict) else None
    last = watch.get("last") if isinstance(watch.get("last"), dict) else None
    return {
        "enabled": watch.get("enabled"), "status": watch.get("status"),
        "sentence": watch.get("sentence"),
        "plate": (watch.get("plate") or {}).get("state"),
        "alert": ({k: alert.get(k) for k in ("id", "level", "problem", "summary", "paused",
                                              "pause_error", "open")} if alert else None),
        "last_look": ({k: last.get(k) for k in ("layer", "decision", "problem", "summary",
                                                 "confidence")} if last else None),
        "next_look": (watch.get("next") or {}).get("layer") if watch.get("next") else None,
    }


def summarise_state(state: dict) -> dict:
    """The panel's state trimmed to what a caller deciding what to do needs."""
    studio = state.get("studio") or {}
    return {
        "ok": True,
        "studio": {"installed": studio.get("installed"), "version": studio.get("version"),
                   "running": studio.get("running"),
                   "install": (studio.get("install") or {}).get("phase")},
        "printers": [{k: p.get(k) for k in (
            "id", "name", "model", "online", "state", "stage", "printing", "progress",
            "remaining_min", "layer", "total_layers", "file", "nozzle_c",
            "nozzle_target_c", "bed_c", "bed_target_c", "chamber_c", "speed",
            "chamber_light", "ams", "ams_units", "active_tray", "external_spool", "error_code",
            "hms_count", "hms", "fans", "connection_error", "waiting_print")}
            | {"failure_detection": _detection(p.get("failure_detection"))}
            for p in state.get("printers") or [] if isinstance(p, dict)],
        "jobs": [{k: j.get(k) for k in ("id", "kind", "state", "phase", "file",
                                        "source", "output", "error", "printer")}
                 for j in (state.get("jobs") or [])[:5] if isinstance(j, dict)],
    }


def _forward(method: str, path: str, payload: dict | None) -> dict:
    body = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        f"{PANEL_URL}{path}", data=body, method=method,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        try:
            detail = str(json.loads(exc.read().decode() or "{}").get("error", ""))
        except (ValueError, OSError, UnicodeDecodeError):
            detail = ""
        return {"ok": False, "error": detail or
                f"The BRUH Bambu Studio panel answered HTTP {exc.code} with no reason."}
    except (urllib.error.URLError, OSError) as exc:
        return {"ok": False, "error": f"The BRUH Bambu Studio panel is not answering: {exc}"}


async def handle(request: dict) -> dict:
    kind = str(request.get("kind", ""))
    payload = dict(request.get("payload") or {})
    route = ROUTES.get(kind)
    if route is None:
        return {"ok": False, "error": f"BRUH Bambu Studio does not know how to do "
                                      f"{kind!r}. Known: {', '.join(sorted(ROUTES))}."}
    for old, new in RENAME.get(kind, {}).items():
        if old in payload:
            payload[new] = payload.pop(old)
    method, path, body = route(payload)
    answer = await asyncio.to_thread(_forward, method, path, body)
    if answer.get("ok") is False:
        return answer
    if kind == "get_status":
        return summarise_state(answer)
    if kind == "design_part":
        return {"ok": True, **(answer.get("summary") or {}),
                "started": bool(answer.get("started"))}
    if kind == "add_part":
        return {"ok": True, **(answer.get("summary") or {}),
                "warnings": answer.get("warnings") or []}
    if kind == "design_status":
        if "summary" in answer:
            return {"ok": True, **answer["summary"], "brain": answer.get("brain")}
        return {"ok": True, "brain": answer.get("brain"), "parts": answer.get("parts") or []}
    if kind == "print_part":
        job = answer.get("job") or {}
        return {"ok": True, "sentence": answer.get("sentence", ""), "plan": answer.get("plan"),
                "job": {k: job.get(k) for k in ("id", "state", "phase", "printer", "error")}}
    return answer


async def request_loop() -> None:
    REQ_DIR.mkdir(parents=True, exist_ok=True)
    RES_DIR.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            for path in sorted(REQ_DIR.glob("*.json")):
                try:
                    age = time.time() - path.stat().st_mtime
                    request = json.loads(path.read_text())
                except (ValueError, OSError):  # not JSON, not text, or withdrawn
                    path.unlink(missing_ok=True)
                    continue
                # Unlinked before the work: a request that makes this fall
                # over must not be retried on every poll, starting a print
                # each time it nearly works. One that is already gone was
                # withdrawn by the integration, which has told its caller so.
                try:
                    path.unlink()
                except FileNotFoundError:
                    continue
                request_id = str(request.get("id", "")) if isinstance(request, dict) else ""
                if not request_id:
                    continue
                if age > MAX_AGE_S:
                    _log(f"{request.get('kind')} was asked for {age / 60:.0f} minutes ago, "
                         "while the add-on was stopped; not done")
                    # Nobody waits longer than this for an answer.
                    if age < TIMEOUT:
                        _write_response(request_id, {"ok": False, "error": (
                            "BRUH Bambu Studio was stopped when this was asked for, so it "
                            "was not done. Ask again.")})
                    continue
                # One task per request, so a print waiting on a slice does
                # not hold up a pause somebody pressed meanwhile.
                # Held, because the loop keeps only a weak reference.
                task = asyncio.create_task(_answer(request_id, request))
                _TASKS.add(task)
                task.add_done_callback(_TASKS.discard)
        except Exception as exc:  # noqa: BLE001 - one bad request must not stop the rest
            _log(f"request loop error: {exc!r}")
        await asyncio.sleep(POLL_INTERVAL)


async def _answer(request_id: str, request: dict) -> None:
    try:
        response = await handle(request)
    except Exception as exc:  # noqa: BLE001 - the caller is waiting for an answer
        _log(f"{request.get('kind')} failed: {exc!r}")
        response = {"ok": False, "error": "BRUH Bambu Studio could not read that request; "
                                          "its log has the details."}
    try:
        _write_response(request_id, response)
    except OSError as exc:
        _log(f"could not write the answer to {request_id}: {exc}")
    _log(f"{request.get('kind')} -> ok={response.get('ok')}")


async def main() -> None:
    _log(f"BRUH Bambu Studio HA bridge starting, panel at {PANEL_URL}")
    await request_loop()


if __name__ == "__main__":
    asyncio.run(main())
