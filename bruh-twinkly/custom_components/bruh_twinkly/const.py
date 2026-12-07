"""Constants for the BRUH Twinkly integration."""

DOMAIN = "bruh_twinkly"
VERSION = "0.1.2"

CONF_HOST = "host"
CONF_PORT = "port"
DEFAULT_PORT = 8107

# The add-on writes this token and the integration sends it as a bearer token.
# Both sides read /config, so nothing about it crosses a network to arrive.
TOKEN_PATH = ".bruh_twinkly/api_token"

SCAN_INTERVAL_S = 30
# A summary is quick. An action can render a look and write it into the
# lights' memory, and with the memory managed write back the looks kept
# there too, which on a 600-bulb set is a minute or more.
SUMMARY_TIMEOUT_S = 20
ACTION_TIMEOUT_S = 300

SERVICE_PLAY_LOOK = "play_look"
SERVICE_TURN_ON = "turn_on"
SERVICE_TURN_OFF = "turn_off"
SERVICE_SET_BRIGHTNESS = "set_brightness"
SERVICE_SAVE_LOOK = "save_look"
SERVICE_DELETE_LOOK = "delete_look"
SERVICE_GET_STATUS = "get_status"
SERVICE_REFRESH = "refresh"

# Every service is the add-on action of the same name.
ACTIONS = (
    SERVICE_PLAY_LOOK,
    SERVICE_TURN_ON,
    SERVICE_TURN_OFF,
    SERVICE_SET_BRIGHTNESS,
    SERVICE_SAVE_LOOK,
    SERVICE_DELETE_LOOK,
    SERVICE_GET_STATUS,
)

# The services that only read: they answer and change nothing.
READ_ONLY = {SERVICE_GET_STATUS}

STYLES = ["steady", "twinkle", "sparkle", "breathe", "drift", "candle", "snowfall", "glow"]
ARRANGEMENTS = ["mixed", "sequence", "bands"]
