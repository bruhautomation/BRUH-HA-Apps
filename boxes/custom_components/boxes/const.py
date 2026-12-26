"""Constants for the Boxes integration."""

DOMAIN = "boxes"
VERSION = "0.2.4"

CONF_HOST = "host"
CONF_PORT = "port"
CONF_REMIND = "remind"
CONF_REMIND_AT = "remind_at"
CONF_REMIND_TO = "remind_to"
DEFAULT_REMIND_AT = "08:00:00"
DEFAULT_PORT = 8111

# The app writes this token and the integration sends it as a bearer token.
# Both sides read /config, so nothing about it crosses a network to arrive.
TOKEN_PATH = ".boxes/api_token"

SCAN_INTERVAL_S = 15
REQUEST_TIMEOUT_S = 20

CARDS_FILE = "boxes-cards.js"
CARDS_URL_BASE = "/boxes_cards"
# Every Boxes sensor carries this attribute, which is how a card finds it
# after somebody renames the entity.
ATTR_KIND = "boxes"

EVENT_ADDED = "boxes_added"
EVENT_FINISHED = "boxes_finished"

REPEAT_UNITS = ["never", "day", "week", "month", "year"]
STATUSES = ["open", "active", "overdue", "done", "all"]

SERVICE_ADD = "add_box"
SERVICE_UPDATE = "update_box"
SERVICE_COMPLETE = "complete_box"
SERVICE_REOPEN = "reopen_box"
SERVICE_PROGRESS = "set_progress"
SERVICE_STEP = "check_step"
SERVICE_ACTIVE = "set_active"
SERVICE_DELETE = "delete_box"
SERVICE_UNDO = "undo"
SERVICE_GET = "get_boxes"
SERVICE_REFRESH = "refresh"

# Each service and the app's action behind it.
ACTIONS = {
    SERVICE_ADD: "add",
    SERVICE_UPDATE: "update",
    SERVICE_COMPLETE: "complete",
    SERVICE_REOPEN: "reopen",
    SERVICE_PROGRESS: "progress",
    SERVICE_STEP: "step",
    SERVICE_ACTIVE: "pin",
    SERVICE_DELETE: "delete",
    SERVICE_UNDO: "undo",
    SERVICE_GET: "get",
}
READ_ONLY = {SERVICE_GET}
