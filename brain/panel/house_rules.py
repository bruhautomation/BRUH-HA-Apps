"""House rules: a person's own standing limits, compiled into the gate.

"Never turn the heating above 23." "Don't touch the garage after 22:00."
Sentences like these are what a household would tell a sitter, and until
now the only place to say one was a chat turn that the next conversation
forgot. A rule here is written once in words (`settings_store.house_rules`),
compiled once into a small matcher by a cheap run (`compile_prompt`,
`RULE_SCHEMA`), validated in code (`clean_compiled`), and from then on the
action gate checks every proposed call against it without a model.

Three rules about rules.

**They only ever tighten** (`tighten`). A matching rule can turn the gate's
allow into ask or deny, and an ask into deny; nothing here can turn a deny
or an ask into an allow, and a rule that compiled into something this
module cannot read is no rule at all rather than a loose one. The floors
underneath — the protected list, the voice exposure gate, the tripwire —
are untouched, because this runs after them.

**The matcher is code, the words are the person's.** The compile run turns
a sentence into domains, entities, areas, services, a time window and a
value ceiling; the gate then matches the consequence set against those, so
a page the assistant read cannot argue a rule away — it never reaches the
matcher. The run that compiles is shown the rule and nothing else.

**What a rule could not be compiled into is said**, per rule, with the
reason (`compiled` is None and `error` names it), because a rule a person
believes is guarding the garage and is not is worse than no rule.

Stdlib only.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

import atomic_write
import prompt_kit

FILE = Path(os.environ.get("BRAIN_HOUSE_RULES_FILE", "/data/house_rules.json"))
MAX_RULES = 10
MAX_RULE_CHARS = 200
VERDICTS = ("ask", "deny")
# The values a ceiling may be about: the data keys a service call carries
# that a person thinks of as "how much".
CEILING_KEYS = frozenset({"temperature", "target_temp_high", "brightness",
                          "brightness_pct", "volume_level", "percentage",
                          "position", "humidity"})
# One value under more than one name. A thermostat takes one temperature or a
# range, and a lamp's level is 0 to 255 or a percentage.
_TEMPERATURES = frozenset({"temperature", "target_temp_high", "target_temp_low"})
# The other services that can do what a rule names, and when: always, only
# with the right value, or "maybe" for one that goes either way.
_ALSO = {
    "open_cover": {"toggle": "maybe", "set_cover_position": "position",
                   "turn_on": "yes"},
    "close_cover": {"toggle": "maybe", "set_cover_position": "position",
                    "turn_off": "yes"},
    "open_valve": {"toggle": "maybe", "set_valve_position": "position"},
    "close_valve": {"toggle": "maybe", "set_valve_position": "position"},
    "unlock": {"open": "yes"},
    "turn_on": {"toggle": "maybe", "set_hvac_mode": "hvac_mode",
                "set_temperature": "hvac_mode", "set_percentage": "percentage"},
    "turn_off": {"toggle": "maybe", "set_hvac_mode": "hvac_mode",
                 "set_temperature": "hvac_mode",
                 "set_percentage": "percentage"},
    "media_play": {"play_media": "yes", "media_play_pause": "maybe"},
    "play_media": {"media_play": "yes", "media_play_pause": "maybe"},
}
# What each of those is done to: `turn_on` opens a cover and not a lamp.
_DONE_TO = {"open_cover": "cover", "close_cover": "cover",
            "open_valve": "valve", "close_valve": "valve", "unlock": "lock",
            "media_play": "media_player", "play_media": "media_player"}
# Services that raise a capped value by a step, so to an amount the call does
# not say.
_RAISES = {"volume_up": "volume_level", "increase_speed": "percentage"}
_STEPS = frozenset({"brightness_step", "brightness_step_pct"})
# Domains whose services act on other domains' things.
_ANY_DOMAIN = frozenset({"homeassistant", "group", "scene", "script"})
_NAME = re.compile(r"^[a-z0-9_]+$")
_ENTITY = re.compile(r"^[a-z_][a-z0-9_]*\.[a-z0-9_]+$")
_TIME = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

RULE_SCHEMA = {
    "type": "object",
    "properties": {
        "understood": {"type": "boolean", "description":
                       "false if the rule cannot be expressed this way."},
        "domains": {"type": "array", "items": {"type": "string"},
                    "description": "Home Assistant domains it is about "
                    "(light, climate, cover, lock, switch, media_player, "
                    "fan, ...)."},
        "entities": {"type": "array", "items": {"type": "string"},
                     "description": "Entity ids, only if the rule names "
                                    "one exactly."},
        "areas": {"type": "array", "items": {"type": "string"},
                  "description": "Room names the rule mentions, lower "
                  "case, as a person says them (\"garage\", \"kids room\")."},
        "services": {"type": "array", "items": {"type": "string"},
                     "description": "Service names when the rule is about "
                     "one action (\"open_cover\", \"set_temperature\"); "
                     "empty for \"don't touch\"."},
        "after": {"type": "string", "description":
                  "24-hour HH:MM the rule starts applying."},
        "before": {"type": "string", "description":
                   "24-hour HH:MM it stops applying; \"after 22:00\" "
                   "alone runs to \"06:00\"."},
        "ceiling_key": {"type": "string", "description":
                        "The value the rule caps (\"temperature\"). A lamp's "
                        "percentage is \"brightness_pct\"; \"volume_level\" "
                        "runs from 0 to 1."},
        "ceiling": {"type": "number"},
        "verdict": {"type": "string", "enum": list(VERDICTS),
                    "description": "deny for never / don't; ask for "
                                   "check with me / ask first."},
        "why": {"type": "string", "description":
                "One short sentence restating the rule."},
    },
    "required": ["understood", "verdict"],
    "additionalProperties": False,
}

# Model-facing: the matcher is read by the gate's code and validated by
# `clean_compiled`; only `why` is ever shown, as a restatement of the
# person's own rule. The rule text is somebody's words, so it is fenced.
# A tool-less schema run — the per-field guidance is in RULE_SCHEMA.
COMPILE_SYSTEM = prompt_kit.assemble(
    "You turn one household rule, written in plain words, into a matcher "
    "a smart-home gate checks every action against.",
    inputs="You are shown the rule and nothing else.",
    tools="",
    good=(
        "Fills in only what the rule says and leaves every other field "
        "empty; a rule that cannot be expressed this way is "
        "understood false. Never guess."),
    example=(
        "\"Never turn the heating above 23 after 22:00\" → domains "
        "[climate], services [set_temperature], after \"22:00\", before "
        "\"06:00\", ceiling_key \"temperature\", ceiling 23, verdict deny, "
        "understood true, why \"No heating above 23 at night.\""),
    person_facing=False,
)


def digest(rules: list[str]) -> str:
    return hashlib.sha256(json.dumps(rules).encode()).hexdigest()[:16]


def clean_rules(value) -> list[str]:
    """The rule sentences, trimmed and capped, or a ValueError."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("house_rules must be a list of sentences")
    out: list[str] = []
    for item in value:
        text = " ".join(str(item or "").split())[:MAX_RULE_CHARS]
        if text and text not in out:
            out.append(text)
    if len(out) > MAX_RULES:
        raise ValueError(f"at most {MAX_RULES} house rules")
    return out


def compile_prompt(rule: str) -> str:
    return f"THE RULE:\n{json.dumps(rule)}"


def clean_compiled(raw) -> tuple[dict | None, str]:
    """`(matcher, "")` or `(None, why)` — read in code, never trusted."""
    if not isinstance(raw, dict):
        return None, "the compile run's answer could not be read"
    if raw.get("understood") is not True:
        return None, "brAIn could not turn this rule into something it can check"
    verdict = str(raw.get("verdict") or "").strip().lower()
    if verdict not in VERDICTS:
        return None, "the rule did not say whether to ask or refuse"

    def names(key, pattern):
        out = []
        for item in raw.get(key) or []:
            value = str(item or "").strip().lower()
            if not pattern.match(value):
                return None
            out.append(value)
        return out

    domains = names("domains", _NAME)
    entities = names("entities", _ENTITY)
    services = names("services", _NAME)
    if domains is None or entities is None or services is None:
        return None, "the rule named something that is not a domain, entity or service"
    areas = [" ".join(str(a or "").lower().split())[:60]
             for a in raw.get("areas") or [] if str(a or "").strip()]
    if not (domains or entities or areas):
        return None, "the rule does not say what it is about"
    after = str(raw.get("after") or "").strip()
    before = str(raw.get("before") or "").strip()
    for t in (after, before):
        if t and not _TIME.match(t):
            return None, f"{t!r} is not a time"
    out = {"domains": domains, "entities": entities, "areas": areas,
           "services": services, "after": after, "before": before,
           "verdict": verdict,
           "why": " ".join(str(raw.get("why") or "").split())[:200]}
    key = str(raw.get("ceiling_key") or "").strip().lower()
    if key:
        if key not in CEILING_KEYS or not isinstance(raw.get("ceiling"),
                                                     (int, float)):
            return None, "the rule caps a value brAIn cannot check"
        out["ceiling_key"] = key
        out["ceiling"] = float(raw["ceiling"])
    return out, ""


def load() -> dict:
    """`{"digest", "rules": [{text, compiled, error}], "error"}`. Never raises."""
    try:
        data = json.loads(FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"digest": "", "rules": [], "error": ""}
    except (OSError, ValueError) as exc:
        return {"digest": "", "rules": [], "error": f"unreadable: {exc}"}
    if not isinstance(data, dict) or not isinstance(data.get("rules"), list):
        return {"digest": "", "rules": [], "error": "not a rules file"}
    rules = []
    for row in data["rules"]:
        if not isinstance(row, dict):
            continue
        matcher, why = clean_compiled({**(row.get("compiled") or {}),
                                       "understood": True}) \
            if isinstance(row.get("compiled"), dict) else (None,
                                                           row.get("error") or "")
        rules.append({"text": str(row.get("text") or "")[:MAX_RULE_CHARS],
                      "compiled": matcher, "error": str(why or "")[:200]})
    return {"digest": str(data.get("digest") or ""), "rules": rules,
            "error": ""}


def save(rows: list[dict], texts: list[str]) -> None:
    if not FILE.parent.is_dir():
        raise OSError(f"{FILE.parent} does not exist")
    atomic_write.write_text(FILE, json.dumps(
        {"digest": digest(texts), "rules": rows, "at": int(time.time())},
        indent=1))


def _in_window(rule: dict, minute: int) -> bool:
    after, before = rule.get("after"), rule.get("before")
    if not after and not before:
        return True
    def mins(t):
        h, m = t.split(":")
        return int(h) * 60 + int(m)
    a = mins(after) if after else 0
    b = mins(before) if before else 24 * 60
    if a <= b:
        return a <= minute < b
    return minute >= a or minute < b       # wraps midnight (22:00–06:00)


def _over_ceiling(rule: dict, calls: list[dict]) -> bool:
    key = rule.get("ceiling_key")
    for call in calls:
        value = (call.get("data") or {}).get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) \
                and value > rule["ceiling"]:
            return True
    return False


def _number(value) -> float | None:
    """A level however it was written: Home Assistant reads `"28"` as 28."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    return number if number == number else None


def _levels(node, depth: int = 0):
    """Every `(key, value)` in a call's data, a script's variables included."""
    if depth > 6 or not isinstance(node, (dict, list)):
        return
    for item in node if isinstance(node, list) else [node]:
        for key, value in item.items() if isinstance(item, dict) else ():
            if isinstance(value, (dict, list)):
                yield from _levels(value, depth + 1)
            else:
                yield str(key).strip().lower(), value


def _over(rule: dict, act: dict) -> str:
    """"yes" when this act sets the capped value past its cap, "maybe" when
    what it sets cannot be read or may not be what the rule is about."""
    key, cap = rule["ceiling_key"], rule["ceiling"]
    if key == "volume_level" and cap > 1:
        cap /= 100                  # "no louder than 30" is a percentage
    said = ""
    levels = list(_levels(act["data"]))
    if act["service"] in ("open_cover", "open_valve"):
        levels.append(("position", 100))
    if key == _RAISES.get(act["service"]):
        said = "maybe"
    for got, raw in levels:
        value = _number(raw)
        if got in _STEPS and key in ("brightness", "brightness_pct") \
                and (value is None or value > 0):
            said = "maybe"
            continue
        if {key, got} == {"brightness", "brightness_pct"}:
            value = value and value * (2.55 if got == "brightness_pct"
                                       else 1 / 2.55)
        elif got != key and not {key, got} <= _TEMPERATURES:
            continue
        if value is None:
            if isinstance(raw, str) and "{" in raw:
                said = "maybe"      # a template: only the run would tell
        elif value > cap:
            # The top of a range cools a house, so only its owner can say
            # whether it is what "never above 23" was about.
            if got == "target_temp_high" and got != key:
                said = "maybe"
            else:
                return "yes"
    return said


def _does(rule: dict, act: dict, kinds: set[str]) -> str:
    """Whether this act is what the rule is about: "yes", "maybe" or "".
    `kinds` are the domains of what it acts on, empty when nobody knows."""
    if rule.get("ceiling_key"):
        return _over(rule, act)
    if not rule["services"] or act["service"] in rule["services"]:
        return "yes"
    said = ""
    for want in rule["services"]:
        how = _ALSO.get(want, {}).get(act["service"])
        if want in _DONE_TO and kinds \
                and not kinds & (_ANY_DOMAIN | {_DONE_TO[want]}):
            continue
        if how in ("position", "percentage"):
            level = _number(act["data"].get(how))
            how = "maybe" if level is None else "yes" if (level > 0) == (
                want in ("open_cover", "open_valve", "turn_on")) else \
                "maybe" if how == "position" and 0 < level < 100 else ""
        elif how == "hvac_mode":
            mode = str(act["data"].get(how) or "").strip().lower()
            how = "" if not mode else "maybe" if "{" in mode else \
                "yes" if (mode != "off") == (want == "turn_on") else ""
        if how == "yes":
            return "yes"
        said = said or how or ""
    return said


def _breaks(rule: dict, hit: list[dict], cons: dict, minute: int,
            guessed: bool) -> str:
    """Whether anything this call sets going breaks the rule, however it is
    spelled: "yes", "maybe" when brAIn cannot tell, or "". A step that runs
    later is asked about the minute it runs."""
    ids = {e["entity_id"] for e in hit}
    said = ""
    for act in cons.get("acts") or []:
        if not _in_window(rule, (minute + act["later"]) % 1440):
            continue
        mine = bool(ids) if act["entities"] is None \
            else bool(ids.intersection(act["entities"]))
        unsure = act["blind"] and (
            not rule["domains"] or act["domain"] in _ANY_DOMAIN
            or act["domain"] in rule["domains"])
        kinds = {act["domain"]}
        if act["domain"] in _ANY_DOMAIN:
            kinds = {i.split(".", 1)[0] for i in (
                ids if act["entities"] is None
                else ids.intersection(act["entities"]))}
        did = _does(rule, act, kinds) if mine or unsure else ""
        if did == "yes" and mine and not guessed:
            return "yes"
        said = said or ("maybe" if did else "")
    return said


def _same_area(area, areas: list[str]) -> bool:
    """"Kid's Room" is the room somebody writes as "kids room"."""
    def bare(name) -> str:
        return re.sub(r"[\W_]+", "", str(name or "").lower())
    return str(area or "").lower() in areas or (
        bool(bare(area)) and bare(area) in map(bare, areas))


def decide(cons: dict, stored: dict, minute: int) -> tuple[str, str] | None:
    """`check` over what `load` answered: a rules file that will not read is
    rules nobody can check, which is a question and not "there are none"."""
    if stored.get("error"):
        return "ask", ("brAIn could not read your house rules, so it cannot "
                       "check this against them")
    return check(cons, stored["rules"], minute)


def check(cons: dict, rules: list[dict], minute: int) -> tuple[str, str] | None:
    """The strictest rule this call breaks, as `(verdict, why)`, or None.
    A call that may break one, where brAIn cannot tell, is `ask`.

    `minute` is the house's local minute of the day."""
    worst: tuple[str, str] | None = None
    # A group is one entity to everything else; to a rule it is its members.
    ents = (cons.get("entities") or []) + (cons.get("grouped") or [])
    calls = cons.get("calls") or []
    for row in rules:
        rule = row.get("compiled") if isinstance(row, dict) else None
        if not rule:
            continue
        # Which room is a guess while the rooms could not be read, so a rule
        # about one is a question and never quietly not about this.
        guessed = bool(rule["areas"] and cons.get("rooms_unread"))
        hit = [e for e in ents
               if (not rule["entities"] or e["entity_id"] in rule["entities"])
               and (not rule["domains"] or e["domain"] in rule["domains"])
               and (not rule["areas"] or guessed
                    or _same_area(e.get("area"), rule["areas"]))]
        plain = hit and _in_window(rule, minute) and (
            not rule["services"] or any(c.get("service") in rule["services"]
                                        for c in calls)) and (
            not rule.get("ceiling_key") or _over_ceiling(rule, calls))
        said = "yes" if plain and not guessed else \
            _breaks(rule, hit, cons, minute, guessed) or (plain and "maybe")
        if not said:
            continue
        verdict = rule["verdict"] if said == "yes" else "ask"
        why = f"your house rule: “{row.get('text')}”"
        if said == "maybe":
            why += " (brAIn cannot tell whether this breaks it)"
        if worst is None or (verdict == "deny" and worst[0] != "deny"):
            worst = (verdict, why)
    return worst


_ORDER = {"allow": 0, "ask": 1, "deny": 2}


def tighten(verdict: str, rule: tuple[str, str] | None) -> tuple[str, bool]:
    """`(verdict, changed)` — the stricter of the two. Never looser."""
    if not rule:
        return verdict, False
    if _ORDER.get(rule[0], 0) > _ORDER.get(verdict, 2):
        return rule[0], True
    return verdict, False


__all__ = ["COMPILE_SYSTEM", "FILE", "MAX_RULES", "RULE_SCHEMA", "VERDICTS",
           "check", "clean_compiled", "clean_rules", "compile_prompt",
           "decide", "digest", "load", "save", "tighten"]
