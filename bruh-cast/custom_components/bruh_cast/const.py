"""Constants for the BRUH Cast integration."""

DOMAIN = "bruh_cast"

CONF_HOST = "host"
CONF_PORT = "port"
CONF_USER = "user_id"
DEFAULT_PORT = 8113

# The add-on writes this token and the integration sends it as a bearer token.
# Both sides read /config, so nothing about it crosses a network to arrive.
TOKEN_PATH = ".bruh_cast/api_token"

SCAN_INTERVAL_S = 10
SUMMARY_TIMEOUT_S = 30
# How long the add-on may not answer before that is an error in the log. An
# update or a restart takes it away for less; its entities are unavailable
# from the first poll it misses.
AWAY_S = 180
# Showing a page waits for the screen to have it: a device wakes and connects
# first, which is up to 20 seconds, and a heavy dashboard loads for as long.
ACTION_TIMEOUT_S = 90

# The user the add-on's pages are signed in as.
USER_NAME = "BRUH Cast"
TOKEN_NAME = "BRUH Cast screens"

# Service: the add-on's action. The first list anybody may call; the second
# changes which screens there are and what is on them, so a person who
# calls one has to be an administrator.
ACTIONS = {
    "show": "show",
    "go_home": "go_home",
    "reload": "reload",
    "hide": "hide",
}
ADMIN_ACTIONS = {
    "set_screen": "set",
    "remove_screen": "remove",
    "approve_screen": "approve",
    "connect_device": "connect_device",
    "set_page": "set_page",
    "remove_page": "remove_page",
    "room_layout": "layout",
}
SERVICE_GET_STATUS = "get_status"
SERVICE_LOOK = "look"
SERVICE_REFRESH = "refresh"
