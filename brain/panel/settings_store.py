"""Global runtime settings for brAIn.

One JSON file (atomic tmp+replace, like insight storage) holds the settings
the panel's ⚙ dialog edits at runtime — no add-on restart needed:

  auto_enabled    — master switch. False pauses ALL scheduled generation
                    (manual "Generate"/"Refresh all" still work — clicking a
                    button is an explicit ask).
  plan            — the user's Claude subscription: "pro" | "max5" | "max20".
                    Used to estimate the 5-hour session token allowance when
                    real account utilization isn't available.
  budget_percent  — how much of a 5-hour session window everything on the
                    account may use before auto-refresh pauses (5-100).
  budget_no_limit — True is the slider's position past 100%: "No limit, run
                    until Anthropic rate-limits". Its own boolean rather than
                    a percentage, so no value an older install stored can
                    mean it, and `budget_percent` is kept for when it is
                    switched off again. Off by default.
  terminal_ui     — which face the Terminal tab wears: "chat" (Claude Code
                    rendered as messages) or "classic" (ttyd + tmux, the
                    character grid). Both drive the same CLI with the same
                    permissions; the difference is entirely presentation.
  chat_max_sessions — an optional limit on how many conversations may hold
                    a live Claude Code process at once. None (the default)
                    is no limit: every conversation may be live and busy at
                    once, and only memory puts an IDLE one to sleep
                    (chat_session.MEM_FLOOR_MB). A number (1-32) is a
                    person's own choice: past it, the least recently active
                    IDLE one is stopped and reopens with --resume. Every
                    save before "No limit" wrote the old default 3 back, so
                    a 3 stored without `chat_max_sessions_v` is read once
                    as no limit (the next save records the version, and a
                    3 chosen after that is kept); any other number is kept.
  capture         — whether every card run writes what the analyst was
                    sent and what it answered to /data/capture, so a
                    prompt change can be scored against real houses. OFF
                    by default: a house's entity names are a floor plan,
                    and nothing leaves the add-on until a person exports
                    one from ⚙ → Diagnostics.
  thermal_outdoor — the outdoor temperature sensor every room's heat-loss
                    model is measured against, when somebody has chosen
                    one on the Knowledge tab. None means "let brAIn rank
                    them" (`thermal.choose_outdoor`), which is the
                    default; a choice is only ever an entity id.
  camera_confirm  — the cameras brAIn may look at on its own (voice, a
                    task, the Resident confirming a trip): empty by
                    default, a list of camera entity ids, validated by
                    `camera_policy.clean_cameras`. A person in the chat or
                    the terminal is not asked; they are the one looking.
  chat_model      — the chat terminal's own model, chosen from the chat
                    itself. None means "follow the global model option":
                    the chat is where a different model is most often
                    wanted for one conversation, and making that choice
                    global would silently change what every insight run
                    costs.

It can also hold the add-on's Configuration-tab options, but only as a
FALLBACK: those seven settings normally live in the add-on's own options via
the Supervisor (see addon_options.py), so the panel and the Configuration
tab always agree. When the Supervisor isn't reachable the panel stores them
here instead; each is None when unset, meaning "use the startup value":

  refresh_hours      — default interval for cards without their own (0-168)
  history_days       — days of history/statistics per analysis (1-30)
  history_keep_runs  — past runs kept per category (0-200)
  history_keep_days  — days past runs are kept (0-365)
  model              — Claude model override ("" is treated as unset)
  timeout_minutes    — per-generation hard timeout (2-30)
  dangerously_skip_permissions — "Let brAIn act without asking": the
                       terminal and the chat stop asking before each change
                       (`permission_mode.py`). A boolean, and the one option
                       here that is not about generation — it is mirrored
                       the same way so ⚙ and the Configuration tab are one
                       switch with two doors.

File shape: {"auto_enabled": true, "plan": "pro", "budget_percent": 25,
"refresh_hours": 12, ...} — option keys may be absent or null (= unset).
Missing or corrupt files fall back to defaults, and unknown keys are ignored.

This module deliberately avoids aiohttp so the test suite can import it
without the add-on runtime.
"""
from __future__ import annotations

import hashlib
import json
import os
import re

import atomic_write
import notify_kinds

SETTINGS_FILE = os.environ.get("BRAIN_SETTINGS_FILE", "/data/settings.json")

PLANS = ("pro", "max5", "max20")

# The Terminal tab's two faces. "chat" is the default because it is the
# one that works on the device most people open the panel on; the grid is
# still there, one press away, for everything a grid is actually for.
TERMINAL_UIS = ("chat", "classic")
TERMINAL_UI_VERSION = 2

# How a run gets its data. "search" is the default because posting five
# hundred entities to answer a question about one room is the expensive
# thing this add-on does; "snapshot" is the old single-turn path, kept as a
# setting AND as the automatic fallback when a search run fails.
GATHER_MODES = ("search", "snapshot")

# The three positions of the thinking dial; see DEFAULTS["thinking"].
THINKING_LEVELS = ("light", "normal", "generous")

# When a scheduled card is allowed to spend a Claude run.
#   "changed" — the age floor AND something the card reads has moved
#               since the stored run: a new finding in its domains, an
#               edit to memory.md, a measurement rebuilt, feedback, a
#               rewritten focus. The default, because a card regenerated
#               over identical inputs produces the same card at full
#               price and teaches people the dashboard is a timer.
#   "always"  — the age floor alone, which is what every release before
#               this one did.
#   "never"   — nothing is scheduled; Generate and Refresh still work,
#               because pressing a button is an explicit ask.
REFRESH_MODES = ("changed", "always", "never")

# The add-on options the first-run flow asks for. They are written to the
# add-on's own options, and kept HERE only when the Supervisor would not
# take them, as a fallback *under* its value: a Configuration-tab entry
# always wins. Each is None
# when nobody has chosen — never "" — so "unset" and "deliberately
# blank" stay different answers.
NOTIFY_KEYS = ("findings_notify_service", "notify_quiet_start",
               "notify_quiet_end", "morning_brief")
MAX_SERVICE_CHARS = 120

# Runtime-overridable add-on options: name → allowed integer range.
# None (or absent) = use the value from the add-on's Configuration tab.
OPTION_RANGES = {
    "refresh_hours": (0, 168),
    "history_days": (1, 30),
    "history_keep_runs": (0, 200),
    "history_keep_days": (0, 365),
    "timeout_minutes": (2, 30),
}
MAX_MODEL_CHARS = 100

# Boolean add-on options mirrored the same way: name → nothing to clamp.
# Kept apart from OPTION_RANGES because an int check would read True as 1.
OPTION_BOOLS = ("dangerously_skip_permissions",)

# The chat's live-process cap. A range rather than a free integer for the
# same reason budget_percent has one: the low end has to leave the chat
# usable and the high end has to leave the box usable.
CHAT_SESSIONS_RANGE = (1, 32)
DEFAULT_CHAT_SESSIONS = None   # no limit
# The version a stored `chat_max_sessions` was saved under. Every save before
# "No limit" wrote the old default (3) back whether or not anybody chose it,
# so a 3 with no version is read ONCE as no limit, the owner's decision; the
# next save writes the version, and a 3 chosen from then on is kept. Any
# other unversioned number was somebody's choice and is kept as it is.
CHAT_SESSIONS_VERSION = 2
OLD_DEFAULT_CHAT_SESSIONS = 3

DEFAULTS = {
    # A fresh install has no cards and no schedule. brAIn studies the home
    # first, then proposes cards grounded in what it actually found — a
    # generic "Climate" card on an unknown house says nothing useful.
    "onboarded": False,
    "auto_enabled": True,
    # How an insight run gets its data.
    #   "search" — Claude is given a MAP of the home (domain counts, areas, a
    #              few anchors) plus read-only Home Assistant tools, and
    #              fetches what the question actually needs. Far cheaper on a
    #              targeted question, and the only path that can afford
    #              history on one.
    #   "snapshot" — the whole slimmed home is posted up front, one turn, no
    #              tools. Deterministic and the fallback whenever a search
    #              run fails, so nothing depends on the model behaving.
    "gather_mode": "search",
    # See REFRESH_MODES. `auto_refresh_hours` is still the floor between
    # runs; this decides what has to be true once the floor is cleared.
    "refresh_mode": "changed",
    # Written once, by the first onboarding that finishes: this install's
    # card set is what the homeowner accepted, not the nine that ship in
    # the code. Absent on an install that onboarded before this existed,
    # which is what keeps its cards exactly where they are.
    "curated_categories": False,
    "findings_notify_service": None,
    "notify_quiet_start": None,
    "notify_quiet_end": None,
    "morning_brief": None,
    "plan": "pro",
    "budget_percent": 25,
    "budget_no_limit": False,
    "terminal_ui": "classic",
    "terminal_ui_v": 2,
    "refresh_hours": None,
    "history_days": None,
    "history_keep_runs": None,
    "history_keep_days": None,
    "model": None,
    "timeout_minutes": None,
    "dangerously_skip_permissions": None,
    "chat_model": None,
    "chat_max_sessions": DEFAULT_CHAT_SESSIONS,
    "chat_max_sessions_v": CHAT_SESSIONS_VERSION,
    # How hard brAIn thinks, as one word rather than a model per job. The
    # model plan (model_plan.py) tiers every run — Haiku looks, Sonnet
    # thinks, Opus acts — and this steps the tiers down ("light": cheaper
    # where being wrong is cheap) or up ("generous": a stronger model on
    # investigations and cards). The global `model` option, when typed,
    # still overrides every job, which is what it did before.
    "thinking": "normal",
    # See the module docstring. A settings key rather than a config.yaml
    # option because it is switched on while looking at the panel, for a
    # week, and then off again — a Configuration-tab option would cost a
    # restart at each end of that.
    "capture": False,
    # YOLO mode: every approval and every limit brAIn keeps stands down —
    # the action gate's floors and model, the protected list, the shell
    # hook, the MCP server's refusals, a fix plan waiting for Apply, the
    # chat's and the terminal's permission prompts. Opt in, off by default,
    # a panel setting so it is switched in the panel where it is explained.
    "yolo_mode": False,
    # "Is it safe tonight?" asked on its own, once per new update, so an
    # update reaches Today already assessed (the redesign's capability
    # decision 5). On by default — the doc's recommendation — and the one
    # switch that turns the scheduled run back into a press.
    "upgrade_advice_auto": True,
    # Talk it through in chat (`interpret.DRAFT_KINDS`): words that would
    # become a draft to approve (a timed or once-only action, a rule, an
    # automation change, a set of scenes) go to the conversation instead,
    # which does them directly. Off by default: a draft is the safer path.
    "talk_first": False,
    # Producers whose findings are not wanted: a check id as `check:<id>`
    # or an insight category's id. "Stop raising these" on the Findings
    # tab writes one here; `triage.gate` drops a row from any of them
    # before it is filed. A panel setting because it is pressed while
    # looking at the row that earned it, and because the scorecard that
    # argues for it lives on the same tab.
    "muted_sources": [],
    # Rules whose hold by their own record the household lifted in
    # ⚙ › Diagnostics ("Let it report", 1577): ``{source: the Wrong count
    # it was lifted at}``. Another Wrong past that count holds it again
    # (`findings_store.scorecard`'s `hold_lifted`, `rule_record.lifted`).
    "holds_lifted": {},
    # See the module docstring. A panel setting because it is chosen while
    # looking at the reference brAIn picked and the reasons it gave.
    "thermal_outdoor": None,
    # The calendars brAIn may read for what is coming up (`occasions.py`),
    # as entity ids. EMPTY by default and only ever what somebody ticked:
    # a calendar is the most personal thing a house holds, and "brAIn read
    # my calendar" has to be a thing a person chose.
    "occasion_calendars": [],
    # Entities a person has named as tripwires (`security.py`): any acting
    # call on one is refused by the MCP chokepoint and files a security
    # case. Beside the one brAIn creates on a press, not instead of it.
    "honeytoken_entities": [],
    # See the module docstring and `camera_policy`. Empty: no camera is
    # looked at unattended until somebody ticks it.
    "camera_confirm": [],
    # The header's mark (`header_brand.py`): "logo", "name" or "custom";
    # None is "never chose" — the name while Personality is on, else the
    # logo, which is what every install did before this existed.
    "header_brand": None,
    "header_text": "",
}
HEADER_BRANDS = ("logo", "name", "custom")
HEADER_TEXT_MAX = 24

# An entity id, and nothing else: this one is read by the nightly pass
# and compared against the states, so it has no business holding prose.
_ENTITY_RE = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")
MAX_ENTITY_CHARS = 255

MAX_CALENDARS = 10
_CALENDAR_RE = re.compile(r"^calendar\.[a-z0-9_]{1,120}$")


def clean_calendars(value) -> list[str]:
    """A list of calendar entity ids — checked, deduped, capped — or a
    ValueError. An id that is not a calendar's is refused rather than
    dropped: a typo silently reading nothing is the failure to avoid."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("occasion_calendars must be a list of calendar ids")
    out: list[str] = []
    for item in value:
        if not isinstance(item, str) or not _CALENDAR_RE.match(item.strip()):
            raise ValueError(f"{str(item)[:60]!r} is not a calendar entity id")
        item = item.strip()
        if item not in out:
            out.append(item)
    if len(out) > MAX_CALENDARS:
        raise ValueError(f"at most {MAX_CALENDARS} calendars")
    return out


# How many producers may be muted. There are about forty checks and a
# handful of categories; a list past this is a Findings tab switched off
# one row at a time, which is what `enable_insights` is for.
MAX_MUTED = 60
MAX_SOURCE_CHARS = 64


def clean_sources(value) -> list[str]:
    """A list of producer ids — trimmed, deduped, capped — or a ValueError."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("muted_sources must be a list of producer ids")
    out: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ValueError("every muted source is a string")
        item = item.strip()[:MAX_SOURCE_CHARS]
        if item and item not in out:
            out.append(item)
    if len(out) > MAX_MUTED:
        raise ValueError(f"at most {MAX_MUTED} producers can be muted")
    return out


def clean_holds_lifted(value) -> dict[str, int]:
    """``{producer id: Wrong count}`` — trimmed, capped — or a ValueError."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("holds_lifted must map producer ids to counts")
    out: dict[str, int] = {}
    for key, count in value.items():
        key = str(key or "").strip()[:MAX_SOURCE_CHARS]
        if not key or isinstance(count, bool) or not isinstance(count, int):
            raise ValueError("every lifted hold is a producer id and a count")
        out[key] = max(0, count)
    if len(out) > MAX_MUTED:
        raise ValueError(f"at most {MAX_MUTED} holds can be lifted")
    return out


def holds_lifted() -> dict[str, int]:
    """The lifted holds. Never raises: unreadable lifts nothing, so a rule
    the household keeps marking Wrong stays held."""
    try:
        return clean_holds_lifted(load().get("holds_lifted"))
    except (ValueError, OSError):
        return {}


def muted() -> set[str]:
    """The producers whose findings are not wanted, as a set. Never raises:
    an unreadable settings file mutes nothing, which is the direction in
    which being wrong shows a card rather than hiding one."""
    try:
        return set(clean_sources(load().get("muted_sources")))
    except (ValueError, OSError):
        return set()


_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
MAX_SCHEDULE_TIMES = 6


def load() -> dict:
    """The effective settings — stored values over defaults."""
    out = dict(DEFAULTS)
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return out
    if not isinstance(data, dict):
        return out
    if isinstance(data.get("onboarded"), bool):
        out["onboarded"] = data["onboarded"]
    if isinstance(data.get("auto_enabled"), bool):
        out["auto_enabled"] = data["auto_enabled"]
    if isinstance(data.get("capture"), bool):
        out["capture"] = data["capture"]
    if isinstance(data.get("yolo_mode"), bool):
        out["yolo_mode"] = data["yolo_mode"]
    if isinstance(data.get("upgrade_advice_auto"), bool):
        out["upgrade_advice_auto"] = data["upgrade_advice_auto"]
    if isinstance(data.get("talk_first"), bool):
        out["talk_first"] = data["talk_first"]
    if data.get("plan") in PLANS:
        out["plan"] = data["plan"]
    # The Ask tab is Claude Code's own terminal from 4.0. Every save before
    # then wrote the old default ("chat") back, so a stored value counts only
    # once it carries the version it was chosen under.
    if (data.get("terminal_ui") in TERMINAL_UIS
            and data.get("terminal_ui_v") == TERMINAL_UI_VERSION):
        out["terminal_ui"] = data["terminal_ui"]
    out["terminal_ui_v"] = TERMINAL_UI_VERSION
    if data.get("gather_mode") in GATHER_MODES:
        out["gather_mode"] = data["gather_mode"]
    if data.get("refresh_mode") in REFRESH_MODES:
        out["refresh_mode"] = data["refresh_mode"]
    if data.get("thinking") in THINKING_LEVELS:
        out["thinking"] = data["thinking"]
    if isinstance(data.get("curated_categories"), bool):
        out["curated_categories"] = data["curated_categories"]
    if isinstance(data.get("morning_brief"), bool):
        out["morning_brief"] = data["morning_brief"]
    for key in ("findings_notify_service", "notify_quiet_start",
                "notify_quiet_end"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            out[key] = value.strip()[:MAX_SERVICE_CHARS]
    pct = data.get("budget_percent")
    if isinstance(pct, int) and not isinstance(pct, bool) and 5 <= pct <= 100:
        out["budget_percent"] = pct
    if isinstance(data.get("budget_no_limit"), bool):
        out["budget_no_limit"] = data["budget_no_limit"]
    for name, (lo, hi) in OPTION_RANGES.items():
        val = data.get(name)
        if isinstance(val, int) and not isinstance(val, bool) and lo <= val <= hi:
            out[name] = val
    for name in OPTION_BOOLS:
        if isinstance(data.get(name), bool):
            out[name] = data[name]
    lo, hi = CHAT_SESSIONS_RANGE
    sessions = data.get("chat_max_sessions")
    if isinstance(sessions, int) and not isinstance(sessions, bool) \
            and lo <= sessions <= hi \
            and not (sessions == OLD_DEFAULT_CHAT_SESSIONS
                     and data.get("chat_max_sessions_v")
                     != CHAT_SESSIONS_VERSION):
        out["chat_max_sessions"] = sessions
    out["chat_max_sessions_v"] = CHAT_SESSIONS_VERSION
    if data.get("header_brand") in HEADER_BRANDS:
        out["header_brand"] = data["header_brand"]
    if isinstance(data.get("header_text"), str):
        out["header_text"] = _one_line(data["header_text"], HEADER_TEXT_MAX)
    try:
        out["occasion_calendars"] = clean_calendars(
            data.get("occasion_calendars"))
    except ValueError:
        # Unreadable is NONE: the wrong direction here reads a calendar
        # nobody chose.
        pass
    try:
        out["muted_sources"] = clean_sources(data.get("muted_sources"))
    except ValueError:
        # A list that cannot be read mutes nothing: the wrong direction
        # here hides a card.
        pass
    try:
        out["holds_lifted"] = clean_holds_lifted(data.get("holds_lifted"))
    except ValueError:
        pass
    _load_notify_policy(data, out)
    for key in ("model", "chat_model"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            out[key] = value.strip()[:MAX_MODEL_CHARS]
    outdoor = data.get("thermal_outdoor")
    if isinstance(outdoor, str) and _ENTITY_RE.match(outdoor) \
            and len(outdoor) <= MAX_ENTITY_CHARS:
        out["thermal_outdoor"] = outdoor
    try:
        out["honeytoken_entities"] = clean_entity_list(
            data.get("honeytoken_entities"))
    except ValueError:
        # A list that cannot be read is no tripwire rather than a crash on
        # every settings read; the MCP chokepoint's other floors still hold.
        pass
    try:
        import camera_policy  # noqa: PLC0415 — the one validator
        out["camera_confirm"] = camera_policy.clean_cameras(
            data.get("camera_confirm"))
    except (ValueError, ImportError):
        # A list that cannot be read allows no camera: the wrong direction
        # here takes a picture.
        out["camera_confirm"] = []
    return out


MAX_HONEYTOKENS = 10


def clean_entity_list(value) -> list[str]:
    """A short list of entity ids, or a ValueError naming the bad one."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("honeytoken_entities must be a list of entity ids")
    out: list[str] = []
    for item in value:
        eid = str(item or "").strip().lower()
        if not _ENTITY_RE.match(eid) or len(eid) > MAX_ENTITY_CHARS:
            raise ValueError(f"{str(item)[:60]!r} is not an entity id")
        if eid not in out:
            out.append(eid)
    if len(out) > MAX_HONEYTOKENS:
        raise ValueError(f"at most {MAX_HONEYTOKENS} tripwire entities")
    return out


def clean_option(key: str, value):
    """Validate one Configuration-tab option; returns the stored form.

    None means "unset" for every option, and an empty/blank model string
    normalizes to None. Raises ValueError on anything else out of range.
    Shared with the add-on-options path so both surfaces enforce exactly
    the ranges declared in config.yaml's schema.
    """
    if key in OPTION_RANGES:
        lo, hi = OPTION_RANGES[key]
        if value is not None and (
                not isinstance(value, int) or isinstance(value, bool)
                or not lo <= value <= hi):
            raise ValueError(f"{key} must be an integer {lo}-{hi} or null")
        return value
    if key == "model":
        if value is not None and not isinstance(value, str):
            raise ValueError("model must be a string or null")
        return (value or "").strip()[:MAX_MODEL_CHARS] or None
    if key in OPTION_BOOLS:
        # A boolean or nothing. A string "true" is refused rather than
        # read, because a switch that turns off asking is the one setting
        # a typo must not be able to turn on.
        if value is not None and not isinstance(value, bool):
            raise ValueError(f"{key} must be true, false or null")
        return value
    raise ValueError(f"unknown option: {key}")


def is_option(key: str) -> bool:
    """True for the settings that mirror an add-on Configuration option."""
    return key in OPTION_RANGES or key == "model" or key in OPTION_BOOLS


def option_overrides() -> dict:
    """Stored option overrides that are actually set (for migration)."""
    stored = load()
    return {k: stored[k] for k in DEFAULTS
            if is_option(k) and stored.get(k) is not None}


def clear_option_overrides() -> None:
    """Drop every stored option override, keeping the panel-only settings.

    Called once the values have been promoted into the add-on's own
    options, so there is exactly one place they can come from.
    """
    merged = {k: v for k, v in load().items() if not is_option(k)}
    _write(merged)


def merged(fields: dict) -> dict:
    """The settings as they would be with these fields saved, validated and
    not written.

    Raises ValueError on invalid input. Unknown keys are rejected so typos
    surface instead of silently doing nothing.
    """
    clean: dict = {}
    for key, value in fields.items():
        if key == "onboarded":
            # Set by the first-run flow, not by the Settings dialog. It
            # gates whether this home has any cards at all.
            if not isinstance(value, bool):
                raise ValueError("onboarded must be a boolean")
            clean[key] = value
        elif key == "auto_enabled":
            if not isinstance(value, bool):
                raise ValueError("auto_enabled must be a boolean")
            clean[key] = value
        elif key == "capture":
            if not isinstance(value, bool):
                raise ValueError("capture must be a boolean")
            clean[key] = value
        elif key == "yolo_mode":
            if not isinstance(value, bool):
                raise ValueError("yolo_mode must be a boolean")
            clean[key] = value
        elif key == "upgrade_advice_auto":
            if not isinstance(value, bool):
                raise ValueError("upgrade_advice_auto must be a boolean")
            clean[key] = value
        elif key == "talk_first":
            if not isinstance(value, bool):
                raise ValueError("talk_first must be a boolean")
            clean[key] = value
        elif key == "header_brand":
            if value is not None and value not in HEADER_BRANDS:
                raise ValueError(
                    f"header_brand must be one of {', '.join(HEADER_BRANDS)}")
            clean[key] = value
        elif key == "header_text":
            if not isinstance(value, str):
                raise ValueError("header_text must be text")
            clean[key] = _one_line(value, HEADER_TEXT_MAX)
        elif key == "muted_sources":
            clean[key] = clean_sources(value)
        elif key == "holds_lifted":
            clean[key] = clean_holds_lifted(value)
        elif key == "occasion_calendars":
            clean[key] = clean_calendars(value)
        elif key in NOTIFY_POLICY_KEYS or key in ("speak_first", "notify_level"):
            clean[key] = clean_notify_policy(key, value)
        elif key == notify_kinds.SETTING:
            clean[key] = notify_kinds.clean(value)
        elif key == "honeytoken_entities":
            clean[key] = clean_entity_list(value)
        elif key == "plan":
            if value not in PLANS:
                raise ValueError(f"plan must be one of {', '.join(PLANS)}")
            clean[key] = value
        elif key == "gather_mode":
            if value not in GATHER_MODES:
                raise ValueError(
                    f"gather_mode must be one of {', '.join(GATHER_MODES)}")
            clean[key] = value
        elif key == "refresh_mode":
            if value not in REFRESH_MODES:
                raise ValueError(
                    f"refresh_mode must be one of {', '.join(REFRESH_MODES)}")
            clean[key] = value
        elif key == "curated_categories":
            if not isinstance(value, bool):
                raise ValueError("curated_categories must be a boolean")
            clean[key] = value
        elif key == "morning_brief":
            # Tri-state on purpose: None is "nobody has said", which is
            # what lets the add-on option answer instead.
            if value is not None and not isinstance(value, bool):
                raise ValueError("morning_brief must be a boolean or null")
            clean[key] = value
        elif key in NOTIFY_KEYS:
            if value is not None and not isinstance(value, str):
                raise ValueError(f"{key} must be a string or null")
            clean[key] = (value or "").strip()[:MAX_SERVICE_CHARS] or None
        elif key == "terminal_ui":
            if value not in TERMINAL_UIS:
                raise ValueError(
                    f"terminal_ui must be one of {', '.join(TERMINAL_UIS)}")
            clean[key] = value
        elif key == "thinking":
            if value not in THINKING_LEVELS:
                raise ValueError(
                    f"thinking must be one of {', '.join(THINKING_LEVELS)}")
            clean[key] = value
        elif key == "budget_percent":
            if not isinstance(value, int) or isinstance(value, bool) \
                    or not 5 <= value <= 100:
                raise ValueError("budget_percent must be an integer 5-100")
            clean[key] = value
        elif key == "budget_no_limit":
            if not isinstance(value, bool):
                raise ValueError("budget_no_limit must be a boolean")
            clean[key] = value
        elif key == "chat_max_sessions":
            lo, hi = CHAT_SESSIONS_RANGE
            if value is not None and (
                    not isinstance(value, int) or isinstance(value, bool)
                    or not lo <= value <= hi):
                raise ValueError(
                    f"chat_max_sessions must be null (no limit) or an "
                    f"integer {lo}-{hi}")
            clean[key] = value
        elif key == "thermal_outdoor":
            # None (or "") is "let brAIn rank them".
            if value is not None and not isinstance(value, str):
                raise ValueError("thermal_outdoor must be an entity id or null")
            value = (value or "").strip()
            if value and (not _ENTITY_RE.match(value)
                          or len(value) > MAX_ENTITY_CHARS):
                raise ValueError("thermal_outdoor must be an entity id")
            clean[key] = value or None
        elif key == "camera_confirm":
            import camera_policy  # noqa: PLC0415 — the one validator
            clean[key] = camera_policy.clean_cameras(value)
        elif key == "chat_model":
            # A panel setting, not a Configuration-tab option: it never
            # reaches the add-on's options, so an empty chat picker cannot
            # blank the global model.
            if value is not None and not isinstance(value, str):
                raise ValueError("chat_model must be a string or null")
            clean[key] = (value or "").strip()[:MAX_MODEL_CHARS] or None
        elif is_option(key):
            clean[key] = clean_option(key, value)
        else:
            raise ValueError(f"unknown setting: {key}")
    return {**load(), **clean}


def save(fields: dict) -> dict:
    """Merge validated fields into the stored settings (`merged`); returns
    the result."""
    out = merged(fields)
    _write(out)
    return out


def _write(settings: dict) -> None:
    """Persist the settings file atomically (tmp + replace)."""
    atomic_write.write_store(SETTINGS_FILE, settings)


def clean_schedule(value) -> list[str] | None:
    """Validate a per-category run schedule: a list of "HH:MM" times.

    Returns a normalized, sorted, de-duplicated list ("7:30" → "07:30"),
    None for null/empty (= no schedule), and raises ValueError otherwise.
    Shared by prompt_store overrides and user_categories.
    """
    if value is None:
        return None
    if not isinstance(value, list):
        raise ValueError("schedule must be a list of HH:MM times or null")
    times: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ValueError("schedule times must be strings like \"07:30\"")
        m = _TIME_RE.match(item.strip())
        if not m:
            raise ValueError(f"bad schedule time {item!r} — use 24h HH:MM")
        norm = f"{int(m.group(1)):02d}:{m.group(2)}"
        if norm not in times:
            times.append(norm)
    if len(times) > MAX_SCHEDULE_TIMES:
        raise ValueError(f"at most {MAX_SCHEDULE_TIMES} schedule times")
    return sorted(times) or None


# ---------------------------------------------------------------------------
# Who hears what, when — the household's own sentence (W2D)
# ---------------------------------------------------------------------------
#
#   notify_policy         — one sentence, in the household's own words, about
#                           what is worth an interruption and when: "wake me
#                           for water, smoke, the freezer or the front door
#                           at night; batteries can wait for Saturday". The
#                           dispatcher (`dispatch.py`) reads it before a
#                           notify-tier finding is sent. Free text on
#                           purpose: the alternative is the dozen options it
#                           replaces, and nobody can say which of a severity
#                           floor, an urgency table and two hour boxes they
#                           meant when what they meant was a sentence.
#   notify_policy_learned — clauses the household AGREED to from a learned
#                           suggestion ("Notifications about the garden
#                           lights can wait for the morning list."). Kept
#                           apart from the sentence so each one is shown on
#                           its own and can be taken back on its own — a
#                           clause spliced into somebody's sentence is one
#                           they cannot find again to remove.
#
# Neither can widen anything. The sentence is read by a model whose every
# answer is checked in code (a closed vocabulary, a bounded hold, words that
# may name only the row's own entities), and nothing it says can delay or
# reword an escalating row or mute a critical one.
NOTIFY_POLICY_KEYS = ("notify_policy", "notify_policy_learned")
NOTIFY_POLICY_MAX = 400
NOTIFY_LEARNED_MAX = 12
NOTIFY_CLAUSE_MAX = 200
#   speak_first           — say a serious, urgent house-check finding out
#                           loud on the voice satellite in the room somebody
#                           is in, as well as sending it to the phone. OFF by
#                           default: a voice in the room is louder than a
#                           phone in a pocket, and nobody should meet it
#                           without having asked for it (`household.py`).
#   notify_level          — how far down the severities a phone may ring,
#                           chosen on ⚙ › Notifications as a few plain levels
#                           (#1598): one of `NOTIFY_LEVELS`, or "" for "the
#                           add-on option decides", the default, so an
#                           install that never presses a level behaves as
#                           every release before it. Read by
#                           `server._findings_notify_target` over the option,
#                           because it is what somebody pressed last.
#   notify_kinds          — which phones hear each kind of message, how it
#                           sounds and when it waits. Empty by default, which
#                           is one phone for everything (`notify_kinds.py`).
NOTIFY_LEVELS = ("critical", "serious", "warning", "info")
DEFAULTS.update({"notify_policy": "", "notify_policy_learned": [],
                 "speak_first": False, "notify_level": "",
                 notify_kinds.SETTING: {}})

_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")


def _one_line(value: str, cap: int) -> str:
    """Whitespace collapsed and control characters gone: the sentence is
    pasted into a prompt between fences, and a newline is how a block of
    text stops looking like one line somebody typed."""
    return " ".join(_CONTROL.sub(" ", value).split())[:cap]


def _clean_clause(item) -> dict | None:
    if not isinstance(item, dict):
        return None
    clause = _one_line(str(item.get("clause") or ""), NOTIFY_CLAUSE_MAX)
    if not clause:
        return None
    ident = re.sub(r"[^a-z0-9]", "", str(item.get("id") or "").lower())[:16]
    at = item.get("at")
    # A clause written without an id gets one from its own words, so the
    # same clause read twice is the same clause to the ✕ that removes it.
    ident = ident or hashlib.sha1(clause.encode("utf-8")).hexdigest()[:8]
    return {"id": ident,
            "clause": clause,
            "subject": _one_line(str(item.get("subject") or ""), 120),
            "at": int(at) if isinstance(at, (int, float))
            and not isinstance(at, bool) else 0}


def clean_notify_policy(key: str, value):
    """The stored form of one of the three, or a ValueError."""
    if key == "speak_first":
        if not isinstance(value, bool):
            raise ValueError("speak_first must be a boolean")
        return value
    if key == "notify_level":
        if value is None or value == "":
            return ""
        if not isinstance(value, str) or value not in NOTIFY_LEVELS:
            raise ValueError("notify_level must be one of "
                             + ", ".join(NOTIFY_LEVELS))
        return value
    if key == "notify_policy":
        if value is None:
            return ""
        if not isinstance(value, str):
            raise ValueError("notify_policy must be a sentence (a string)")
        return _one_line(value, NOTIFY_POLICY_MAX)
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("notify_policy_learned must be a list of clauses")
    out: list[dict] = []
    seen: set[str] = set()
    for item in value:
        clause = _clean_clause(item)
        if clause is None:
            raise ValueError("every learned clause has a non-empty clause")
        if clause["clause"].lower() in seen:
            continue
        seen.add(clause["clause"].lower())
        out.append(clause)
    if len(out) > NOTIFY_LEARNED_MAX:
        raise ValueError(f"at most {NOTIFY_LEARNED_MAX} learned clauses")
    return out


def _load_notify_policy(data: dict, out: dict) -> None:
    """Read the two back. An unreadable value is the default — an empty
    sentence and no clauses — which is the deterministic path, the one
    every release before this sent."""
    for key in NOTIFY_POLICY_KEYS:
        try:
            out[key] = clean_notify_policy(key, data.get(key))
        except ValueError:
            out[key] = DEFAULTS[key] if key == "notify_policy" else []
    # Anything but an explicit True is off: a value that could not be read
    # must not start a voice in somebody's kitchen.
    out["speak_first"] = data.get("speak_first") is True
    # A level that cannot be read is no level: the add-on option decides.
    level = data.get("notify_level")
    out["notify_level"] = level if isinstance(level, str) and level in NOTIFY_LEVELS else ""
    out[notify_kinds.SETTING] = notify_kinds.read(data.get(notify_kinds.SETTING))


def notify_policy_text(settings: dict | None = None) -> str:
    """The sentence and the agreed clauses, as the dispatcher reads them.

    One string with the clauses after the sentence, because a model
    reading two lists has to decide which wins, and the household's own
    sentence was written first and is the one they can see.
    """
    settings = settings if settings is not None else load()
    parts = [str(settings.get("notify_policy") or "").strip()]
    parts += [str(c.get("clause") or "").strip()
              for c in settings.get("notify_policy_learned") or []
              if isinstance(c, dict)]
    return " ".join(p if p.endswith((".", "!", "?", ";")) else p + "."
                    for p in parts if p)
