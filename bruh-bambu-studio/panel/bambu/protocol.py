"""What a Bambu Lab printer says over MQTT, and what it is told.

Pure functions, no network: the shapes here are the printer's own (topic
`device/<serial>/report` in, `device/<serial>/request` out, as Bambu Studio
and every LAN-mode client speak them), and keeping them apart from the
socket is what lets the tests drive every command and every report without
a printer on the desk.

Two facts decide most of this file.

* A P1 or A1 sends DELTAS. After the `pushall` that opens a session it
  reports only the fields that moved, so a status is the running merge of
  every report since, never the last one alone — reading the last one is a
  printer whose nozzle temperature vanishes the moment its bed warms up.
* `gcode_state` is the only word the printer has for what it is doing, and
  it is upper-case and terse (IDLE, PREPARE, RUNNING, PAUSE, FINISH,
  FAILED, SLICING). It is passed through lower-cased rather than translated
  into a vocabulary of ours, because a state we had not heard of yet would
  otherwise be reported as one we had.
"""
from __future__ import annotations

import json
import re

# print_speed's levels, by the names Bambu Studio shows.
SPEEDS = {"silent": 1, "standard": 2, "sport": 3, "ludicrous": 4}
SPEED_NAMES = {v: k for k, v in SPEEDS.items()}

# Hard ceilings on a temperature somebody (or a misheard voice command)
# asks for. Above the hottest nozzle and bed any Bambu printer ships with,
# and well below what would damage one: a target here is refused, never
# clamped, because "set the bed to 600" clamped to 120 is a bed nobody
# asked to be hot.
MAX_NOZZLE_C = 300
MAX_BED_C = 120

# A gcode line is the one free-text command, so it is checked: one or more
# lines of ASCII G/M/T codes. Anything that is not G-code shaped is refused
# before it reaches a machine with a hot end.
GCODE_LINE = re.compile(r"^\s*(;.*|[GMT]\d+(\.\d+)?([ \t]+[A-Z][-+]?[0-9.]*)*\s*(;.*)?)?$")
MAX_GCODE_LINES = 32

ACTIVE_STATES = {"prepare", "running", "pause", "slicing"}
# project_file's bed_type: what the printer checks the plate against.
BED_TYPES = ("auto", "textured_plate", "hot_plate", "cool_plate", "eng_plate")

# What the printer is doing inside a state, by `stg_cur` (the same table
# Bambu Studio and Handy show the words from). A number not here is passed
# on as "stage N" rather than guessed.
STAGES = {
    0: "Printing", 1: "Auto bed levelling", 2: "Heatbed preheating",
    3: "Vibration compensation", 4: "Changing filament", 5: "M400 pause",
    6: "Paused: filament ran out", 7: "Heating the nozzle",
    8: "Calibrating extrusion", 9: "Scanning the bed surface",
    10: "Inspecting the first layer", 11: "Identifying the build plate",
    12: "Calibrating the micro lidar", 13: "Homing the toolhead",
    14: "Cleaning the nozzle tip", 15: "Checking the extruder temperature",
    16: "Paused by the user", 17: "Paused: the front cover fell",
    18: "Calibrating the micro lidar", 19: "Calibrating extrusion flow",
    20: "Paused: nozzle temperature fault", 21: "Paused: bed temperature fault",
    22: "Unloading filament", 23: "Paused: skipped step",
    24: "Loading filament", 25: "Calibrating motor noise",
    26: "Paused: the AMS was lost", 27: "Paused: heat-break fan too slow",
    28: "Paused: chamber temperature fault", 29: "Cooling the chamber",
    30: "Paused by G-code", 31: "Motor noise showoff",
    32: "Paused: filament over the nozzle", 33: "Paused: cutter fault",
    34: "Paused: first layer fault", 35: "Paused: nozzle clog",
}
# `stg_cur` when there is no stage to name, sent around the start and the end
# of a job (some printers send -1). What it is doing is then its state's word.
NO_STAGE = 255
STAGE_OF_STATE = {"prepare": "Preparing", "running": "Printing", "pause": "Paused",
                  "slicing": "Slicing"}
# The models whose camera is an RTSPS stream on port 322; the rest (P1, A1)
# send JPEG frames on port 6000. ipcam.rtsp_url in a report overrides this.
RTSP_MODELS = {"X1C", "X1", "X1E", "P2S", "H2D", "H2S", "H2C"}
# The models that take only the AMS Lite, which is open to the room and has
# no humidity or temperature sensor. Their reports still carry a `humidity`
# per unit, and a number there is not a reading. The serial prefixes are
# discover.py's for the same two models (a test holds them equal), for a
# printer saved before its model was.
AMS_LITE_MODELS = {"A1", "A1 mini"}
AMS_LITE_SERIALS = ("030", "039")
# The P1 series has no chamber sensor either, and its reports carry a constant
# 5 there. Only that is dropped, so a reading would still be shown.
P1_MODELS = {"P1P", "P1S"}
P1_SERIALS = ("01P", "01S")
# The models sold with the fan beside the plate (`big_fan1_speed`; Bambu
# Studio's own machine profiles say which). A P1P and an X1 can be given one
# and a new model may have it, so theirs is named once it has turned. An A1
# has neither it nor a chamber fan, and its reports carry both all the same.
SIDE_FAN_MODELS = {"X1C", "X1E", "P1S", "P2S", "H2D", "H2S", "H2C"}
# The same for the chamber's fan (`big_fan2_speed`), which an X1 has too.
CHAMBER_FAN_MODELS = SIDE_FAN_MODELS | {"X1"}
# An AMS HT holds one spool, and its unit ids start at 128. How a print names
# one is not known here, so it is shown and never printed from.
AMS_HT_SLOT = 128 * 4
AMS_HT_REFUSED = ("Printing from an AMS HT is not supported here yet. Use a tray of another AMS "
                  "or the external spool, or start the print in Bambu Studio.")


def tray_name(slot: int) -> str:
    """A tray as people count them (trayName in app.js, and the card)."""
    return f"AMS HT {slot // 4 - 127}" if slot >= AMS_HT_SLOT else f"AMS {slot + 1}"


def ams_lite_only(model: str | None, serial: str | None = None) -> bool:
    """Whether this printer can only be fed by an AMS Lite."""
    if model:
        return str(model) in AMS_LITE_MODELS
    return str(serial or "")[:3].upper() in AMS_LITE_SERIALS


def _unit_is_lite(unit: dict) -> bool:
    """A report that names its AMS type as the Lite (some firmware does)."""
    for key in ("ams_type", "type", "product"):
        if "lite" in str(unit.get(key) or "").lower():
            return True
    return False


def _chamber(value, model: str | None, serial: str | None):
    """The chamber's temperature, or None from a printer that cannot measure it."""
    if ams_lite_only(model, serial):
        return None
    value = _num(value)
    p1 = str(model) in P1_MODELS if model else str(serial or "")[:3].upper() in P1_SERIALS
    return None if p1 and value is not None and value <= 5 else value


def deep_merge(base: dict, update: dict) -> dict:
    """Merge a delta report into the running status, in place.

    Lists replace rather than merge: the AMS tray list and the HMS error
    list are each sent whole when they change.
    """
    for key, value in update.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def request(payload: dict, sequence: int) -> str:
    """One request, with the sequence id the printer echoes back."""
    body = json.loads(json.dumps(payload))
    for section in body.values():
        if isinstance(section, dict):
            section["sequence_id"] = str(sequence)
    return json.dumps(body)


def ams_refresh(ams_id: int, slot_id: int) -> dict:
    """Ask the AMS to read a tray's RFID tag again (a Bambu spool's details)."""
    return {"print": {"command": "ams_get_rfid", "ams_id": int(ams_id), "slot_id": int(slot_id)}}


def pushall() -> dict:
    return {"pushing": {"command": "pushall", "version": 1, "push_target": 1}}


def simple(command: str) -> dict:
    """pause, resume and stop."""
    if command not in ("pause", "resume", "stop"):
        raise ValueError(f"unknown print command {command!r}")
    return {"print": {"command": command, "param": ""}}


def speed(level) -> dict:
    name = str(level).strip().lower()
    if name.isdigit() and int(name) in SPEED_NAMES:
        value = int(name)
    elif name in SPEEDS:
        value = SPEEDS[name]
    else:
        raise ValueError("Speed is silent, standard, sport or ludicrous.")
    return {"print": {"command": "print_speed", "param": str(value)}}


def light(on: bool, node: str = "chamber_light") -> dict:
    return {"system": {"command": "ledctrl", "led_node": node,
                       "led_mode": "on" if on else "off",
                       "led_on_time": 500, "led_off_time": 500,
                       "loop_times": 0, "interval_time": 0}}


def gcode(lines: str) -> dict:
    text = str(lines or "").replace("\r", "")
    rows = [r.strip().upper() for r in text.split("\n") if r.strip()]
    if not rows:
        raise ValueError("No G-code given.")
    if len(rows) > MAX_GCODE_LINES:
        raise ValueError(f"At most {MAX_GCODE_LINES} lines of G-code at once.")
    for row in rows:
        if not row.isascii() or not GCODE_LINE.match(row):
            raise ValueError(f"Not a G-code line: {row[:60]!r}")
    return {"print": {"command": "gcode_line", "param": "\n".join(rows) + "\n"}}


def temperature(target: str, celsius) -> dict:
    """A target for the nozzle or the bed, as the G-code Bambu Studio sends."""
    try:
        value = int(round(float(celsius)))
    except (TypeError, ValueError):
        raise ValueError("Give the temperature as a number of °C.") from None
    which = str(target or "").strip().lower()
    if which in ("nozzle", "hotend", "extruder"):
        if not 0 <= value <= MAX_NOZZLE_C:
            raise ValueError(f"A nozzle target is 0–{MAX_NOZZLE_C} °C.")
        return gcode(f"M104 S{value}")
    if which in ("bed", "plate", "heatbed"):
        if not 0 <= value <= MAX_BED_C:
            raise ValueError(f"A bed target is 0–{MAX_BED_C} °C.")
        return gcode(f"M140 S{value}")
    raise ValueError("Temperature target is nozzle or bed.")


def project_file(name: str, plate: int, *, use_ams: bool,
                 ams_mapping: list[int] | None, timelapse: bool,
                 bed_leveling: bool, flow_cali: bool,
                 vibration_cali: bool, subtask: str = "", bed_type: str = "auto",
                 layer_inspect: bool = False) -> dict:
    """Start a sliced .3mf already on the printer's storage.

    `param` names the plate's G-code INSIDE the archive; the archive itself
    is the url. Plates are 1-based, as Bambu Studio numbers them.
    """
    plate = max(1, int(plate or 1))
    return {"print": {
        "command": "project_file",
        "param": f"Metadata/plate_{plate}.gcode",
        "url": f"file:///sdcard/{name}",
        "subtask_name": subtask or re.sub(r"(\.gcode)?\.3mf$", "", name),
        "project_id": "0", "profile_id": "0", "task_id": "0",
        "subtask_id": "0", "md5": "",
        "bed_type": bed_type if bed_type in BED_TYPES else "auto",
        "timelapse": bool(timelapse),
        "bed_leveling": bool(bed_leveling),
        "flow_cali": bool(flow_cali),
        "vibration_cali": bool(vibration_cali),
        "layer_inspect": bool(layer_inspect),
        "use_ams": bool(use_ams),
        "ams_mapping": list(ams_mapping or [0]),
    }}


def _num(value):
    try:
        return round(float(value), 1)
    except (TypeError, ValueError):
        return None


def _tray_colour(raw) -> str:
    text = str(raw or "")
    return f"#{text[:6]}" if re.fullmatch(r"[0-9A-Fa-f]{6,8}", text) else ""


def _int(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _fan(value):
    """A fan's speed as the printer sends it (0–15) in percent."""
    n = _int(value)
    return None if n is None else round(max(0, min(15, n)) / 15 * 100)


def _model_fan(value, fitted: set, model: str | None, serial: str | None):
    """A fan only some models have: None from an A1, which has none, and 0
    only from a model sold with it (`fitted`). From any other printer a 0
    does not say whether there is a fan, and a speed does."""
    if ams_lite_only(model, serial):
        return None
    speed = _fan(value)
    return speed if speed or str(model or "") in fitted else None


def _tray(tray: dict, slot: int, measured: bool = True) -> dict:
    """One tray. An AMS Lite cannot measure what is left (it reports 100 for
    every tray) and the external spool holder cannot either (it reports 0),
    so `measured` False says unknown rather than full or empty."""
    remain = tray.get("remain") if measured else None
    return {
        "slot": slot,
        "type": str(tray.get("tray_type")),
        "name": str(tray.get("tray_sub_brands") or "").strip() or None,
        "colour": _tray_colour(tray.get("tray_color")),
        "remaining": remain if isinstance(remain, int) and remain >= 0 else None,
        "nozzle_min_c": _int(tray.get("nozzle_temp_min")),
        "nozzle_max_c": _int(tray.get("nozzle_temp_max")),
    }


# 0500-0500-0001-0007, "MQTT Command verification failed": firmware with
# Bambu's authorization refuses an unsigned command from a LAN client unless
# Developer Mode is on. Its own text tells people to update Bambu Studio or
# Bambu Handy, which does nothing for a command from Home Assistant.
COMMAND_REFUSED_HMS = "0500_0500_0001_0007"
COMMAND_REFUSED = ("The printer refused the command: it takes commands from Home Assistant "
                   "only with Developer Mode on. Turn it on on the printer, under Settings › "
                   "LAN only mode › Developer mode, then try again.")
# Codes the panel can say more about than Bambu's own page does.
HMS_NOTES = {
    COMMAND_REFUSED_HMS: COMMAND_REFUSED + " The printer's own message about updating Bambu "
                         "Studio or Bambu Handy does not apply to this add-on.",
}


def hms_code(entry: dict) -> str:
    """An HMS entry as the code Bambu's wiki is indexed by (XXXX_XXXX_XXXX_XXXX)."""
    attr, code = _int(entry.get("attr")) or 0, _int(entry.get("code")) or 0
    text = f"{attr:08X}{code:08X}"
    return "_".join(text[i:i + 4] for i in range(0, 16, 4))


def camera_kind(model: str, rtsp_url) -> str:
    """"rtsp", "jpeg", or "disabled" (a printer whose LAN live view is off)."""
    url = str(rtsp_url or "").strip().lower()
    if url == "disable":
        return "disabled"
    if url.startswith("rtsp"):
        return "rtsp"
    return "rtsp" if str(model or "") in RTSP_MODELS else "jpeg"


def stage_of(state: str | None, number: int | None, progress) -> str | None:
    """What the printer is doing, in words: always some while a job is open,
    None once it is over."""
    if state in ("idle", "finish", "failed"):
        return None
    if number is not None and number >= 0 and number != NO_STAGE:
        return STAGES.get(number, f"Stage {number}")
    if state == "running" and isinstance(progress, int) and progress >= 99:
        return "Finishing"
    return STAGE_OF_STATE.get(state)


def summarise(status: dict, model: str | None = None, serial: str | None = None) -> dict:
    """The merged report trimmed to what a person, a sensor or brAIn reads.

    A field the printer has not sent is None, never 0: a nozzle at 0 °C and
    a nozzle nobody has heard about are different claims. `model` (or the
    serial, when no model was saved) says whether the AMS is an AMS Lite,
    whose humidity and temperature are None: it has no sensor for either.
    """
    lite_only = ams_lite_only(model, serial)
    p = status.get("print") if isinstance(status.get("print"), dict) else {}
    state = str(p.get("gcode_state") or "").strip().lower() or None
    lights = {str(item.get("node")): item.get("mode") == "on"
              for item in p.get("lights_report") or [] if isinstance(item, dict)}
    trays = []
    units = []
    ams = p.get("ams") if isinstance(p.get("ams"), dict) else {}
    for unit in ams.get("ams") or []:
        if not isinstance(unit, dict):
            continue
        uid = _int(unit.get("id")) or 0
        sensorless = lite_only or _unit_is_lite(unit)
        units.append({"id": uid, "humidity": None if sensorless else _int(unit.get("humidity")),
                      "temp_c": None if sensorless else _num(unit.get("temp"))})
        for tray in unit.get("tray") or []:
            if not isinstance(tray, dict) or not tray.get("tray_type"):
                continue
            trays.append(_tray(tray, uid * 4 + (_int(tray.get("id")) or 0), not sensorless))
    # tray_now is the slot feeding the nozzle: 254 the external spool, 255 none.
    now = _int(ams.get("tray_now"))
    active = "external" if now == 254 else now if now is not None and now < 64 else None
    vt = p.get("vt_tray") if isinstance(p.get("vt_tray"), dict) else {}
    # The spool holder has no reader: its `remain` (0) is not a measurement.
    external = _tray(vt, 254, measured=False) if vt.get("tray_type") else None
    if external:
        external["slot"] = "external"
    hms = [h for h in p.get("hms") or [] if isinstance(h, dict)]
    error = p.get("print_error")
    remaining = p.get("mc_remaining_time")
    ipcam = p.get("ipcam") if isinstance(p.get("ipcam"), dict) else {}
    return {
        "state": state,
        "printing": state in ACTIVE_STATES,
        "stage": stage_of(state, _int(p.get("stg_cur")), p.get("mc_percent")),
        "progress": p.get("mc_percent") if isinstance(p.get("mc_percent"), int) else None,
        "remaining_min": remaining if isinstance(remaining, int) else None,
        "layer": p.get("layer_num"),
        "total_layers": p.get("total_layer_num"),
        "file": p.get("subtask_name") or p.get("gcode_file") or None,
        "gcode_file": p.get("gcode_file") or None,
        "nozzle_c": _num(p.get("nozzle_temper")),
        "nozzle_target_c": _num(p.get("nozzle_target_temper")),
        "bed_c": _num(p.get("bed_temper")),
        "bed_target_c": _num(p.get("bed_target_temper")),
        "chamber_c": _chamber(p.get("chamber_temper"), model, serial),
        "speed": SPEED_NAMES.get(p.get("spd_lvl")),
        "chamber_light": lights.get("chamber_light"),
        "ams": trays,
        "ams_units": units,
        "active_tray": active,
        "external_spool": external,
        "error_code": error if isinstance(error, int) and error else None,
        "hms_count": len(hms),
        "hms": [hms_code(h) for h in hms][:8],
        "hms_notes": {code: HMS_NOTES[code] for code in map(hms_code, hms) if code in HMS_NOTES},
        "wifi": p.get("wifi_signal") or None,
        "fans": {"part": _fan(p.get("cooling_fan_speed")),
                 "aux": _model_fan(p.get("big_fan1_speed"), SIDE_FAN_MODELS, model, serial),
                 "chamber": _model_fan(p.get("big_fan2_speed"), CHAMBER_FAN_MODELS, model, serial),
                 "heatbreak": _fan(p.get("heatbreak_fan_speed"))},
        "nozzle_diameter": str(p.get("nozzle_diameter") or "") or None,
        "rtsp_url": ipcam.get("rtsp_url") or None,
        "sdcard": p.get("sdcard") if isinstance(p.get("sdcard"), bool) else None,
    }
