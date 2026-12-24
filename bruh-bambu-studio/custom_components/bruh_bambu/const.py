"""Constants shared by the bruh_bambu integration. No Home Assistant imports."""
from __future__ import annotations

import hashlib
from pathlib import Path

DOMAIN = "bruh_bambu"

# /data is invisible to Core, so everything Core reads is mirrored here.
SHARED = Path("/config/.bruh_bambu")
STATE_FILE = SHARED / "state.json"
REQUEST_DIR = SHARED / "requests"
RESPONSE_DIR = SHARED / "responses"
CAMERA_DIR = SHARED / "camera"
# Written when the integration sets up, so the add-on can tell which copy
# Home Assistant is running (and whether a restart is still owed).
RUNNING_FILE = SHARED / "integration.json"

# A print whose file has to be sliced first is minutes of CPU; the panel
# waits up to 15 minutes for it and this waits a little longer, so a
# service never reports a failure about a print that is starting.
REQUEST_TIMEOUT = 1000
# The add-on takes a request off the folder within a second of seeing it. One
# still there after this long has nobody to take it: the caller is told so,
# and the request is withdrawn. Long enough for a restart of the add-on.
PICKUP_TIMEOUT = 60
SCAN_INTERVAL_SECONDS = 5
# The panel rewrites the mirror at least once a minute. Older than this
# and the panel has stopped, so the sensors say so rather than serving the
# last reading as current.
STALE_AFTER_SECONDS = 180

SERVICE_STATUS = "get_status"
SERVICE_LIST_FILES = "list_files"
SERVICE_PRINTER_FILES = "printer_files"
SERVICE_PRINT_FILE = "print_file"
SERVICE_SLICE_FILE = "slice_file"
SERVICE_PAUSE = "pause_print"
SERVICE_RESUME = "resume_print"
SERVICE_STOP = "stop_print"
SERVICE_SPEED = "set_speed"
SERVICE_LIGHT = "set_light"
SERVICE_TEMPERATURE = "set_temperature"
SERVICE_GCODE = "send_gcode"
SERVICE_OPEN = "open_in_studio"
SERVICE_IMPORT = "import_url"
SERVICE_FIND = "find_printers"
SERVICE_RECONNECT = "reconnect"
SERVICE_REFRESH = "refresh"
# Design with brAIn, from outside the panel. Answered at once: a design
# turn takes minutes, so design_part starts it and design_status reads it.
SERVICE_DESIGN = "design_part"
# A design script written elsewhere, built here (Claude's make-a-thing).
SERVICE_ADD_PART = "add_part"
SERVICE_DESIGN_STATUS = "design_status"
SERVICE_PRINT_PART = "print_part"
# Print failure detection.
SERVICE_CHECK_PRINT = "check_print"
SERVICE_ALERT_ACTION = "print_alert_action"
SERVICE_SET_DETECTION = "set_failure_detection"
ALERT_ACTIONS = ["ignore", "pause", "resume", "stop", "plate_clear", "plate_occupied",
                 "start_waiting", "drop_waiting"]
# The tag on a phone's alert, and the prefix on the buttons it carries.
ALERT_TAG = "bruh_bambu_watch_"
WAITING_TAG = "bruh_bambu_waiting_"
ALERT_ACTION_PREFIX = "BRUH_BAMBU_WATCH"

# The printer card, where run.sh puts it and the URL Core serves it from.
# The URL carries a hash of the file because /local is served with a 31-day
# cache header and the add-on rewrites the card in place (BRUH Print's
# `card_url`, for the same reason).
CARD_URL = "/local/bruh_bambu/bruh-bambu-card.js"
CARD_FILE = Path("/config/www/bruh_bambu/bruh-bambu-card.js")
CARD_RETRY_SECONDS = 30
CARD_RETRY_TRIES = 40


def card_url(path: Path) -> str:
    """The URL to register, with the file's own bytes on the end. Reads the
    file, so call it in the executor."""
    return f"{CARD_URL}?v={hashlib.sha256(path.read_bytes()).hexdigest()[:12]}"
