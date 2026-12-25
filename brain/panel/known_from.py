"""How brAIn knows what a report says, in a few everyday words.

A finding, and the chore made from one, says where it came from on the
card's Details, in To Do, in Home Assistant's Repairs and in its to-do
list. Each printed the name of the part of brAIn that filed the row
("Readings outside their usual range", "Climate check", "brAIn, watching
the house"), which is a name nobody in the house has met, and the same row
had two of them on two screens. `of` answers for all four: the assistant's
name, and a short reason somebody can weigh ("from the weather forecast").

**It is worked out when a row is read and never stored**, so a row filed
last month reads right, and `source` / `source_title` stay what scoring,
muting and folding key on. A rule keeps its own name where a person decides
about the rule: the scorecard, the muted list and History (`plain_words`).

**The reason is read off typed fields and is true, or it is left out**: a
house check's by what its catalog entry says it reads (`needs`), an insight
card's by being one, anything else by its id in `PRODUCERS`. Whatever
nothing here knows reads as the assistant alone, never as an id.
"""
from __future__ import annotations

import logging

import checks
import findings_store
import personality
import prompt_store
import security
import user_categories

log = logging.getLogger("brain.known_from")

# Every reason follows the assistant's name, so "it" in one is the assistant.
# What Home Assistant holds for a thing: a check that reads nothing else.
SHOWN = "from what Home Assistant shows"
ITSELF = "from a check on itself"

# What a check reads (its catalog entry's `needs`), most telling first: the
# first of these it has is the reason given.
NEEDS = (
    ("forecast", "from the weather forecast"),
    ("thermal", "from how your rooms warm and cool"),
    ("battery_stats", "from how fast the battery is running down"),
    ("appliances", "from how the appliance usually runs"),
    ("closures", "from how things are usually left at night"),
    ("baselines", "from what is usual here"),
    ("stats", "from the sensor's past readings"),
    ("actions", "from what your automations did"),
    ("traces", "from what your automations did"),
    ("zwave_nodes", "from your Z-Wave network's own records"),
    ("zha_devices", "from your Zigbee network's own records"),
    ("bluetooth", "from how well the Bluetooth signal arrives"),
    ("core_log", "from Home Assistant's log"),
    ("energy_prefs", "from how your Energy dashboard is set up"),
    ("dashboards", "from what is on your dashboards"),
    ("automations", "from how your automations are set up"),
    ("repairs", "from Home Assistant's own list of repairs"),
    ("exposure", "from what your voice assistants can reach"),
    ("ip_bans", "from the addresses Home Assistant has blocked"),
    ("supervisor", "from what Home Assistant reports about itself"),
    ("recorder", "from Home Assistant's own database"),
    ("history_health", "from Home Assistant's own database"),
    ("old_statistics", "from Home Assistant's own database"),
    ("custom_components", "from what is set up in Home Assistant"),
    ("config_entries", "from what is set up in Home Assistant"),
    ("posture", ITSELF),
    ("brain_disk", ITSELF),
    ("on_time", ITSELF),
)
# Read by nearly every check, so they say nothing about this one.
PLAIN_NEEDS = frozenset({"states", "registry"})

# Everything that files a row and is neither a check nor a card.
PRODUCERS = {
    "check:budget.tripped": SHOWN,
    "safety": "from the sensor itself",
    "sre": "from a health check of Home Assistant",
    "healing": "after fixing this more than once",
    "fix": "while fixing something else",
    "followup": "from checking on an earlier fix",
    "correction": "from what you told it",
    "cleanup": "from what you asked it to do",
    "doctor": ITSELF,
    "self_care": ITSELF,
    "house_book": "from a gap in the house book",
    "note": "from a note",
    "morph": "from your dashboard",
    "minecraft_approval": "from what was asked in Minecraft",
    "mute_offer": "from your earlier answers",
    "notify_policy": "from the notifications you dismiss",
    "notify_failing": "from notifications that did not arrive",
    "hypothesis": "from something it noticed",
    "study": "from studying your home",
    "devloop_verify": "from its own updates",
}
LOOKED_INTO = "after looking into it"
ASKED = "from a question you asked"
A_CARD = "from one of your insight cards"


def _check(check_id: str) -> str:
    spec = checks.get_check(check_id) or {}
    if spec.get("known_from"):
        return str(spec["known_from"])
    needs = set(spec.get("needs") or ())
    for need, said in NEEDS:
        if need in needs:
            return said
    return SHOWN if needs and needs <= PLAIN_NEEDS else ""


def _card(source: str) -> str:
    """That one of the insight cards filed it, never which one: a card's
    title is the name of what filed the row."""
    if source.startswith("custom-"):
        return ASKED
    known = (user_categories.get(source)
             if source.startswith(user_categories.ID_PREFIX)
             else prompt_store.effective_category(source))
    return A_CARD if known else ""


def looked_into(row: dict) -> bool:
    """Whether brAIn went and looked into this one: a chore and a case say
    so (`looked_into`), a finding by the `investigation` it carries."""
    return bool(row.get("looked_into", row.get("investigation")))


def reason(row: dict) -> str:
    """The short reason, or "" where there is none to give."""
    source = str(row.get("source") or "").strip()
    title = str(row.get("source_title") or "").strip()
    if source == findings_store.RESIDENT_SOURCE:
        return LOOKED_INTO if looked_into(row) else ""
    # The tripwire and the Security card file under one id; only the
    # tripwire's rows carry its title.
    if source == security.SOURCE and title == security.SOURCE_TITLE:
        return "from the decoy it watches"
    if source in PRODUCERS:
        return PRODUCERS[source]
    if source.startswith("check:"):
        return _check(source[len("check:"):])
    return _card(source) or PRODUCERS.get(source.split(":", 1)[0], "")


def of(row: dict, assistant: str | None = None) -> str:
    """``row``'s source as a person reads it: "brAIn, from the weather
    forecast". ``row`` is a finding, a chore or a case. "" for a to-do
    somebody typed. Never raises."""
    origin = row.get("origin")
    if not row.get("source") and not row.get("source_title") and (
            origin == "hand" or isinstance(origin, dict)):
        return ""
    name = personality.assistant_name() if assistant is None else assistant
    try:
        why = reason(row)
    except Exception as exc:  # noqa: BLE001 — a label, never the row
        log.debug("could not say how a row is known: %s", exc)
        why = ""
    return f"{name}, {why}" if why else name


__all__ = ["looked_into", "of", "reason"]
