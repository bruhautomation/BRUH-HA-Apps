"""What the Timeline calls a thing and what it says happened to it.

`episodes.py` decides what is a row; this is the row's words: a sensor's on
and off in its class's words, every other state as Home Assistant's own
screens say it, never a passing state ("locking") before the one it led to,
and the kind of thing a name leaves out. Pure, and keyed on the domain and the
device class, never on a name.
"""
from __future__ import annotations

import re


def domain_of(entity_id: str) -> str:
    return str(entity_id or "").split(".", 1)[0]


def _norm(state) -> str:
    return str(state or "").strip().lower()


# What a classed `binary_sensor`'s `on` and `off` say, as Home Assistant's
# own frontend words them for that class: a row read "Dryer Problem on",
# the sensor's name and a raw state, where the house means "the dryer
# reported a problem". Keyed on the device class, never on the name.
EVENT_WORDS = {
    # "back to normal" said nothing about WHAT had been wrong (#2437).
    "problem": ("reported a problem", "problem cleared"),
    "door": ("opened", "closed"), "garage_door": ("opened", "closed"),
    "window": ("opened", "closed"), "opening": ("opened", "closed"),
    "motion": ("saw movement", "clear"), "occupancy": ("occupied", "clear"),
    "presence": ("someone there", "nobody there"),
    "moving": ("moving", "still"), "vibration": ("shaking", "still"),
    "sound": ("heard sound", "quiet"),
    "moisture": ("found water", "dry"), "smoke": ("found smoke", "clear"),
    "gas": ("found gas", "clear"),
    "carbon_monoxide": ("found carbon monoxide", "clear"),
    "safety": ("unsafe", "safe"), "tamper": ("tampered with", "clear"),
    "heat": ("hot", "normal"), "cold": ("cold", "normal"),
    "connectivity": ("came online", "went offline"),
    "plug": ("plugged in", "unplugged"), "power": ("powered", "no power"),
    "running": ("running", "stopped"), "battery": ("reported low battery", "battery fine"),
    "battery_charging": ("charging", "not charging"),
    "lock": ("unlocked", "locked"), "light": ("light seen", "dark"),
    "update": ("update available", "up to date"),
}


# What a person's and an alarm panel's raw states say, as Home Assistant's
# frontend words them: a Timeline row read "Sam · home → not_home" and
# "House alarm · disarmed → armed_home" (#1991). Keyed on the domain; a zone
# a person is in is its own name already and stays as it is. Every other
# state is said by `state_said`.
DOMAIN_WORDS = {
    "person": {"home": "home", "not_home": "left"},
    "device_tracker": {"home": "home", "not_home": "left"},
    "alarm_control_panel": {
        "disarmed": "disarmed", "armed_home": "armed, at home",
        "armed_away": "armed, away", "armed_night": "armed, night",
        "armed_vacation": "armed, on vacation",
        "armed_custom_bypass": "armed, custom bypass",
        "arming": "arming", "disarming": "disarming", "pending": "pending",
        "triggered": "triggered"},
    "cover": {"open": "opened", "closed": "closed"},
    "valve": {"open": "opened", "closed": "closed"},
}

# A state in passing says the state it leads to, or nothing until it is there.
PASSING = {"opening": "open", "unlocking": "unlocked", "closing": "",
           "locking": ""}
_MOVING = {"opening": "open", "closing": ""}
LEADS = {"cover": _MOVING, "valve": _MOVING, "lock": PASSING,
         "alarm_control_panel": {"arming": "", "disarming": "", "pending": ""},
         "media_player": {"buffering": ""}}


def leads(entity_id: str) -> dict[str, str]:
    """The states this only passes through, and what each leads to. By domain:
    a dropdown somebody sets to "Pending" has not passed through anything."""
    return LEADS.get(domain_of(entity_id), {})


def _plain(state) -> str:
    """A state with no words of its own, as Home Assistant's frontend says
    it: `heat_cool` is "heat/cool", and no underscore is left in one."""
    from checks._util import state_words  # noqa: PLC0415 — a big package
    return state_words(state)


def state_said(entity_id: str, device_class: str, state,
               name: str = "", own: str = "") -> str:
    """One state in the words the Timeline has for it."""
    return (said_words(entity_id, device_class, name, state, state, own)
            .get("said_last") or _plain(state))


def said_words(entity_id: str, device_class: str, name: str,
               first: str, last: str, own: str = "") -> dict:
    """``{"called", "said_first", "said_last"}`` for a classed
    `binary_sensor`'s row, or ``{}``: its on/off in the class's words, and
    its name without the class's own label when Home Assistant appended it
    ("Dryer Problem" is the dryer's problem sensor, so the row is "Dryer ·
    reported a problem"). Added beside `name`, `first` and `last`, which
    stay what the filters and the grouping read.

    ``own`` is the entity's own name under its device, from the entity
    registry (`original_name` of an entity with `has_entity_name`): a
    `problem` sensor an integration named "Low battery" says what the
    problem is, so its row is "Remote · reported low battery" rather than
    "Remote Low battery · reported a problem" (#1822). Used only when the
    shown name ends with it, so the device's name is what is left."""
    by_domain = DOMAIN_WORDS.get(domain_of(entity_id))
    if by_domain:
        return {"said_first": by_domain.get(_norm(first)) or _plain(first),
                "said_last": by_domain.get(_norm(last)) or _plain(last)}
    klass = str(device_class or "").strip().lower()
    words = EVENT_WORDS.get(klass)
    if domain_of(entity_id) != "binary_sensor" or not words:
        return {}
    said = {"on": words[0], "off": words[1]}
    stem = str(name or "")
    own = " ".join(str(own or "").split())
    if (klass == "problem" and own and own.casefold() != "problem"
            and stem.casefold().endswith(" " + own.casefold())
            and stem[:-len(own)].strip()):
        said["on"] = "reported " + own[:1].lower() + own[1:]
        said["off"] = own[:1].lower() + own[1:] + " cleared"
        out = {"said_first": said.get(_norm(first)) or _plain(first),
               "said_last": said.get(_norm(last)) or _plain(last),
               "called": stem[:-len(own)].strip()}
        return out
    out = {"said_first": said.get(_norm(first)) or _plain(first),
           "said_last": said.get(_norm(last)) or _plain(last)}
    label = klass.replace("_", " ")
    if stem.casefold().endswith(" " + label) and stem[:-len(label)].strip():
        out["called"] = stem[:-len(label)].strip()
    return out


# What KIND of thing a row is about, where the domain and class say it
# outright: a door, a lock, a blind (#2079). The Timeline called a row by its
# name with the class's label taken off ("Patio Door" → "Patio"), so the
# door sensor, the window sensor and the shade on the patio were three rows
# called "Patio" in one section, one saying opened and one closed. Keyed on
# the domain and the device class, never on the name; a class that does not
# say what the thing is (`opening`, an unclassed cover) adds nothing.
KIND_BY_CLASS = {
    "binary_sensor": {"door": "door", "garage_door": "garage door",
                      "window": "window", "lock": "lock"},
    "cover": {"door": "door", "garage": "garage door", "window": "window",
              "gate": "gate", "awning": "awning", "shutter": "shutter",
              "blind": "blind", "curtain": "curtain", "damper": "damper",
              "shade": "shade"},
}
KIND_BY_DOMAIN = {"lock": "lock", "valve": "valve"}
# The second word, only where two rows of one section would otherwise read
# the same: the sensor on a door against the motor that opens it.
ROLE_BY_DOMAIN = {"binary_sensor": "sensor"}


def device_kind(entity_id: str, device_class: str = "") -> str:
    """"door", "lock", "blind"… for the entity, or "" when its domain and
    class do not say."""
    domain = domain_of(entity_id)
    if domain in KIND_BY_DOMAIN:
        return KIND_BY_DOMAIN[domain]
    klass = str(device_class or "").strip().lower()
    return KIND_BY_CLASS.get(domain, {}).get(klass, "")


def _says(name: str, word: str) -> bool:
    """Whether a name already says the word (or its plural)."""
    return bool(re.search(r"(?<![A-Za-z])" + re.escape(word) + r"s?(?![A-Za-z])",
                          name, re.IGNORECASE))


def with_kind(name: str, kind: str) -> str:
    """The name, with the kind of thing added when the name does not say it
    already ("Patio" + door → "Patio door"; "Front Door" stays)."""
    name = str(name or "").strip()
    if not kind or not name or _says(name, kind.split()[-1]):
        return name
    words = kind.split()
    for i in range(len(words) - 1, 0, -1):
        # "Garage" + garage door → "Garage door", not "Garage garage door".
        if name.casefold().endswith(" ".join(words[:i]).casefold()):
            return f"{name} {' '.join(words[i:])}"
    return f"{name} {kind}"


def _settled(states: list[dict], entity_id: str) -> list[dict]:
    """The changes, oldest first, without the states a thing only passes
    through (`leads`). One that is opening is open from then on, and one that
    is closing is closed once it is; what caused the passing state caused the
    one it led to. Only the newest is said as it is, because it is not over."""
    out: list[dict] = []
    passed, owed, through = False, None, leads(entity_id)
    for i, st in enumerate(states):
        named = (st.get("cause") or "unattributed") != "unattributed"
        passing = _norm(st.get("state")) in through and i < len(states) - 1
        if passing:
            st = {**st, "state": through[_norm(st["state"])]}
            if not st["state"]:
                passed, owed = True, st if named else owed
                continue
        if owed and not named:
            st = {**st, "cause": owed["cause"], "by_name": owed.get("by_name") or ""}
        if (out and (passed or passing)
                and _norm(out[-1].get("state")) == _norm(st.get("state"))):
            if (out[-1].get("cause") or "unattributed") == "unattributed":
                out[-1] = {**st, "ts": out[-1]["ts"]}
        else:
            out.append(st)
        passed, owed = passing, None
    return out


def lines(states: list[dict], entity_id: str, device_class: str = "",
          own: str = "") -> list[dict]:
    """Changes of one entity, given oldest first, as the lines a row opens
    onto: newest first, each in words and none of them a passing state."""
    return [{"ts": st.get("ts"), "cause": st.get("cause") or "unattributed",
             "by_name": str(st.get("by_name") or ""),
             "said": state_said(entity_id, device_class, st.get("state"),
                                str(st.get("name") or ""), own)}
            for st in reversed(_settled(states, entity_id))]


__all__ = [
    "EVENT_WORDS", "PASSING", "ROLE_BY_DOMAIN", "device_kind",
    "domain_of", "leads", "lines", "said_words", "state_said", "with_kind",
]
