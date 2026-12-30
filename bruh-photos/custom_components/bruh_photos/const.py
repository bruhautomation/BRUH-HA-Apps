"""Constants for the BRUH Photos integration."""

DOMAIN = "bruh_photos"

CONF_HOST = "host"
CONF_PORT = "port"
DEFAULT_PORT = 8115

# The add-on writes this token and the integration sends it as a bearer token.
# Both sides read /config, so nothing about it crosses a network to arrive.
TOKEN_PATH = ".bruh_photos/api_token"

SCAN_INTERVAL_S = 60
# How long the add-on may not answer before that is an error in the log. An
# update or a restart takes it away for less; its entities are unavailable
# from the first poll it misses.
AWAY_S = 180
TIMEOUT_S = 20
# Adding an album reads it first, and changing one can move its folder.
ACT_TIMEOUT_S = 90
