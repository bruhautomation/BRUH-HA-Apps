"""Constants for the brAIn integration."""

DOMAIN = "brain"

CONF_TIMEOUT = "timeout"
CONF_NAME = "name"
CONF_SYSTEM_PROMPT = "system_prompt"
CONF_MODEL = "model"
CONF_DENIED_SERVICES = "denied_services"
# What one conversation agent may reach. Per agent, because the question is
# per agent: the kitchen speaker anybody can talk to and the agent the owner
# uses from their phone are not the same trust. The agent is the ONLY place
# this is set: the add-on-wide `assist_tool_access` / `assist_exposure` it
# used to fall back to were removed in 2.10. `addon` is still the word an
# agent made before 2.9 carries, so it stays readable here, but it is no
# longer offered and the add-on reads it as `voice`, the narrowest — as it
# does any word it does not know (`assist-worker-pool.ACCESS_LEVELS`).
CONF_ACCESS = "access"
ACCESS_ADDON = "addon"
ACCESS_VOICE = "voice"
ACCESS_HOUSE = "house"
ACCESS_ADMIN = "admin"
ACCESS_LEVELS = {
    ACCESS_VOICE: "Voice assistant — only what you expose to Assist, Home Assistant tools only",
    ACCESS_HOUSE: "Whole house — every entity, Home Assistant tools only (no shell, no file edits)",
    ACCESS_ADMIN: "Full admin — everything the brAIn chat can do: shell, file edits, config, web",
}
DEFAULT_ACCESS = ACCESS_VOICE
CONF_ENABLE_CONVERSATION = "enable_conversation"
CONF_ENABLE_SENSORS = "enable_sensors"
DEFAULT_TIMEOUT = 120
# Automation tasks legitimately run longer than conversations (multi-step
# config edits). Must stay >= the add-on listener's BRAIN_AUTOMATION_TIMEOUT
# default (300s) or results land after the bridge stops waiting.
DEFAULT_TASK_TIMEOUT = 300
DEFAULT_NAME = "brAIn"


def agent_device_name(name) -> str:
    """The device name for a conversation agent called `name`.

    The agent's device used to carry the entry's name bare, and the
    default name is "brAIn" — which is also what the Supervisor calls the
    add-on's own device, so a device picker showed two rows called
    "brAIn". Saying it is an agent keeps them apart and cannot land on any
    of the integration's fixed devices ("brAIn System", "brAIn Memory"…),
    none of which ends in "Agent". A name that already says so is left as
    it is rather than read as "Kitchen agent Agent". Only the display name
    moves: the device's identifier is `agent_<entry id>`, as it always was.
    """
    text = str(name).strip() if name is not None else ""
    if not text:
        text = DEFAULT_NAME
    if text.split()[-1].casefold() == "agent":
        return text
    return f"{text} Agent"
DEFAULT_SYSTEM_PROMPT = ""
# Haiku keeps voice interactions snappy; device control rarely needs a
# bigger model. Users can pick another model per agent in the options flow.
DEFAULT_MODEL = "haiku"

# Model choices shown in the config/options flow.
# Keys are passed to `claude -p --model <key>`.
# "default" means don't pass --model (use Claude Code's default).
AVAILABLE_MODELS = {
    "default": "Default (whatever the terminal uses)",
    "sonnet": "Claude Sonnet (balanced)",
    "opus": "Claude Opus (most capable, slowest)",
    "haiku": "Claude Haiku (fastest — recommended for voice)",
}

# Config entries come in two flavors: conversation agents (the default and
# the only kind that existed before 3.0) and insight jobs.
CONF_ENTRY_TYPE = "entry_type"
ENTRY_TYPE_AGENT = "agent"
ENTRY_TYPE_INSIGHT = "insight"

# Insight job configuration
CONF_INSIGHT_TEMPLATE = "insight_template"
CONF_INSIGHT_PROMPT = "insight_prompt"
CONF_INSIGHT_INTERVAL = "interval_minutes"
CONF_INSIGHT_DAILY_AT = "daily_at"
CONF_INSIGHT_NOTIFY = "notify_service"
DEFAULT_INSIGHT_TIMEOUT = 300

# Event fired on the HA bus when an insight job finishes
EVENT_INSIGHT_COMPLETE = "brain_insight_complete"
# Event fired on the HA bus for each NEW finding the add-on files — the
# automatable half of the Findings tab. The add-on publishes a mirror of
# the findings list to FINDINGS_STATE_FILENAME on the shared volume; the
# integration diffs it and fires one event per new row.
EVENT_FINDING = "brain_finding"
# 2.3's catalogue. A case is the one thing brAIn files, so an automation
# listens for one vocabulary whatever produced it: `brain_case` when one
# opens, `brain_case_ended` when it leaves the feed (answered, cleared or
# fixed), `brain_change` when brAIn itself changed the house. `brain_finding`
# stays, because automations written against it must keep working; it is
# the same moment as `brain_case` for a finding.
EVENT_CASE = "brain_case"
EVENT_CASE_ENDED = "brain_case_ended"
EVENT_CHANGE = "brain_change"
# Dispatcher signal (entry_id appended) for pushing results to the sensor
SIGNAL_INSIGHT_UPDATE = "brain_insight_update_{}"

# Shared directory under /config for add-on <-> integration communication
SHARED_DIR = ".brain"
REQUESTS_DIR = "requests"
RESPONSES_DIR = "responses"
TASKS_DIR = "tasks"
TASK_RESULTS_DIR = "task_results"
# Maps conversation_id -> Claude Code session uuid (written by the add-on's
# assist listener so follow-up turns resume the same Claude session).
SESSIONS_DIR = "sessions"
# Persisted insight results (survive HA restarts)
INSIGHTS_DIR = "insights"
# Long-term home memory (managed by the add-on's brain memory tooling).
# Paths are relative to SHARED_DIR, i.e. /config/.brain/memory/.
MEMORY_DIR = "memory"
MEMORY_INBOX_DIR = "inbox"
MEMORY_FILE = "memory.md"
# Study requests: the integration drops one here, the add-on's watcher
# runs `brain learn` and files whatever it finds through the inbox.
STUDY_REQUESTS_DIR = "study_requests"

# Findings mirror the add-on republishes on every change (see the add-on's
# findings_store._publish_state): {ts, open, by_severity, findings[]}.
FINDINGS_STATE_FILENAME = "findings_state.json"

# The to-do mirror, beside the findings one and published the same way.
# A separate file rather than a key on that one because they are separate
# stores with separate lifetimes — an item outlives the finding that
# raised it, which is the whole reason the list exists.
TODO_STATE_FILENAME = "todo_state.json"

# Where an answer given outside the panel is dropped for the add-on to
# pick up. The panel owns the findings store and is deliberately its only
# writer — port 8099 is unpublished and stays that way — so what crosses
# the gap is a request, not a write.
FINDING_REQUESTS_DIRNAME = "finding-requests"
# Where a one-off intent lands on its way to the panel. A different
# directory from the finding requests rather than a field on them: the
# two are drained by different code, and a queue that has to be sorted
# before it can be applied is two queues sharing a name.
INTENT_REQUESTS_DIRNAME = "intent-requests"

# The identifier prefix on a notification button, and the event the
# companion app fires when one is pressed.
EVENT_MOBILE_ACTION = "mobile_app_notification_action"
ACTION_PREFIX = "brain"
# The panel's own published state: versions, the run journal's last day,
# the last checks pass, the daemon roll-call and the health verdict. Two
# platforms read it now (diagnostics and the health sensor), so the name
# lives here rather than in whichever one was written first.
DIAGNOSTICS_FILENAME = "diagnostics.json"

# Internal HTTP API published by the add-on's worker pool (fast mode). The
# endpoint file on the shared /config volume says it is up, beside its token;
# where it is, is the Supervisor's to say (`addon_address.py`). The
# integration falls back to file IPC whenever HTTP is unavailable.
API_ENDPOINT_FILENAME = "api_endpoint.json"
API_TOKEN_FILENAME = "api_token"
API_PORT = 8098                 # assist-worker-pool.py's

# brAIn's own MCP server for Claude and Claude Duet (`connector.py`): the
# door on Home Assistant's address, and the add-on bridge behind it.
CONNECTOR_URL = "/api/brain/mcp"
CONNECTOR_ENDPOINT_FILENAME = "connector_endpoint.json"
CONNECTOR_TOKEN_FILENAME = "connector_token"
CONNECTOR_PORT = 8097           # connector-bridge.py's
POOL_STATUS_FILENAME = "cache/pool_status.json"
