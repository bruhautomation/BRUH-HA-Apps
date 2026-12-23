"""Constants for the BRight integration."""
from __future__ import annotations

from datetime import timedelta

DOMAIN = "bright"
MANUFACTURER = "BRUH Automation"
MODEL = "BRight Light Show Director"

# The add-on's shared state dir. The canonical state lives under the
# add-on's /data, which HA Core cannot see; the add-on mirrors what the
# integration needs into /config/.bright.
SHARED_DIR = "/config/.bright"
STATE_FILE = f"{SHARED_DIR}/state.json"
COMMAND_REQ_DIR = f"{SHARED_DIR}/requests"
COMMAND_RES_DIR = f"{SHARED_DIR}/responses"

SCAN_INTERVAL = timedelta(seconds=15)

SERVICE_PARTY_MODE = "party_mode"
SERVICE_START_PARTY = "start_party"
SERVICE_START_SHOW = "start_show"
SERVICE_STOP_SHOW = "stop_show"
SERVICE_STATUS = "get_status"
SERVICE_IMPORT_SHOW = "import_show"

# An import compiles a whole show, so it is waited for longer than a start
# or a stop; the add-on's bridge allows the panel a little less than this.
IMPORT_TIMEOUT_S = 100.0
# So do a start and the status, which read the music library for new files.
SLOW_TIMEOUT_S = 50.0
# The add-on takes a request off the disk within a second of its arrival, so
# one still there after this long has nobody to read it.
PICKUP_TIMEOUT_S = 15.0

# The add-on mirrors the names of the saved parties here, because /data is
# invisible to Core and "which parties exist" is a question a dashboard
# asks. Derived and never written by this side.
PARTIES_FILE = f"{SHARED_DIR}/parties.json"

# Whether there is a speaker to play on, and if not why. The add-on's panel
# writes it in the page's own words.
SPEAKER_FILE = f"{SHARED_DIR}/speaker.json"
ISSUE_SPEAKER_GONE = "speaker_gone"
# How long the speaker has to be gone before a repair says so.
SPEAKER_GRACE_S = 300

# The add-on rewrites the state file every five seconds, whatever it is
# doing, so one older than this is an add-on that is not there.
STALE_AFTER_S = 60
STATUS_STOPPED = "stopped"
