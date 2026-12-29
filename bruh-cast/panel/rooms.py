"""What a room's controls hold, and what a finger on them may do.

A room is a Home Assistant area. Its lights, fan or speaker, blinds and
scenes are found by themselves; an administrator may choose otherwise, and a
lock or a switch is there only when one did. Everything a screen asks for is
checked here against that list: a screen can reach its own room and nothing
else, whatever it sends.
"""
from __future__ import annotations

import re
import time

from house import House, HouseError

FRESH = 60
MAX_LIGHTS, MAX_BLINDS, MAX_SWITCHES, MAX_SCENES = 8, 3, 3, 4
OPENS_THE_HOUSE = {"garage", "gate", "door"}      # covers that are a way in, never on a screen
SCENE_ORDER = ("bright", "evening", "relax", "movie", "dim", "night", "off")
PARTS = ("morning", "day", "evening", "night")
PART_NAMES = {"morning": "Good morning", "day": "All off", "evening": "Wind down", "night": "Bedtime"}
PART_WANTS = {"morning": (), "day": ("off",), "evening": ("evening", "relax", "dim"), "night": ("off",)}
PART_BLINDS = {"morning": "open", "day": "", "evening": "close", "night": "close"}
KINDS = {"lights": ("light",), "knob": ("fan", "media_player"), "blinds": ("cover",), "lock": ("lock",),
         "switches": ("switch", "input_boolean"), "scenes": ("scene", "script"),
         "more": ("light", "fan", "media_player", "cover", "climate", "switch", "input_boolean", "lock", "scene",
                  "script", "remote", "button", "input_button", "alarm_control_panel", "camera")}
LIMITS = {"lights": MAX_LIGHTS, "knob": 1, "blinds": MAX_BLINDS, "lock": 1, "switches": MAX_SWITCHES,
          "scenes": MAX_SCENES, "more": 40}
# What a layout may use of its own room without being asked. A lock, a switch,
# a script or a button can be anything, and an alarm or a camera's picture is
# never a matter of course, so somebody allows each one by name.
OWN = {"light", "fan", "media_player", "cover", "climate", "scene", "remote"}
ENTITY = re.compile(r"^[a-z_]+\.[a-z0-9_]{1,200}$")
GONE = (None, "unavailable", "unknown")


def domain(entity: str) -> str:
    return entity.split(".")[0]


def number(value, low: float, high: float) -> float:
    """A number a screen sent, held to its range; anything else is refused."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        raise HouseError("That was not understood.")
    return min(max(float(value), low), high)


def short(name: str, area: str) -> str:
    """"Master Nightstands" in Master Bedroom is "Nightstands"."""
    left, words = {w.lower() for w in area.split()}, name.split()
    while len(words) > 1 and words[0].lower() in left:
        words.pop(0)
    return " ".join(words)[:30]


class Rooms:
    def __init__(self, house: House, saved: dict) -> None:
        self.house = house
        self.chosen: dict[str, dict] = {k: v for k, v in saved.items() if isinstance(v, dict)}
        self._areas: dict[str, dict] = {}      # id -> name, entities
        self._things: dict[str, dict] = {}     # entity -> name, attributes
        self._at = float("-inf")
        self.turn = 0                          # one more each time anything here may be different
        self._clock12 = True

    async def learn(self, fresh: float = FRESH) -> None:
        if time.monotonic() - self._at < fresh:
            return
        areas, devices, listed, states, config = await self.house.ask(
            {"type": "config/area_registry/list"}, {"type": "config/device_registry/list"},
            {"type": "config/entity_registry/list_for_display"}, {"type": "get_states"}, {"type": "get_config"})
        if areas is None or listed is None or states is None:
            raise HouseError("Home Assistant did not say what is in its rooms.")
        by_device = {d["id"]: d.get("area_id") for d in devices or []}
        self._clock12 = (config or {}).get("country") in (None, "US", "CA", "AU", "NZ", "PH", "IN", "MX")
        things = {s["entity_id"]: s for s in states}
        rooms = {a["area_id"]: {"name": a["name"], "entities": []} for a in areas}
        for row in listed.get("entities") or []:
            entity = row.get("ei", "")
            area = row.get("ai") or by_device.get(row.get("di"))
            if area in rooms and entity in things and not row.get("hb") and row.get("ec") is None:
                rooms[area]["entities"].append(entity)
        self._areas = rooms
        self._things = {e: {"name": str((s.get("attributes") or {}).get("friendly_name") or e),
                            "a": s.get("attributes") or {}, "s": s.get("state")} for e, s in things.items()}
        self._at = time.monotonic()
        self.turn += 1

    @property
    def things(self) -> dict[str, dict]:
        """Everything Home Assistant has: its name, and as of the last learning its state
        as `s` and its attributes as `a`."""
        return self._things

    @property
    def known(self) -> dict:
        """Home Assistant's areas; empty until it has been asked."""
        return self._areas

    def area_named(self, name: str) -> str:
        plain = " ".join(name.lower().split())
        return next((k for k, a in self._areas.items() if plain and a["name"].lower() == plain), "")

    def names(self) -> list[dict]:
        """Rooms with something to control."""
        out = [{"id": key, "name": area["name"]} for key, area in self._areas.items()
               if any(domain(e) in ("light", "fan", "cover", "scene") for e in area["entities"])]
        return sorted(out, key=lambda a: a["name"].lower())

    # ------------------------------------------------------- what may be on it

    def fits(self, part: str, entity: str) -> bool:
        """Whether a thing can be that part of a room at all."""
        thing = self._things.get(entity)
        if not thing or domain(entity) not in KINDS[part]:
            return False
        a = thing["a"]
        if domain(entity) == "cover":
            return a.get("device_class") not in OPENS_THE_HOUSE
        if domain(entity) == "lock":
            return not a.get("code_format")          # there is nowhere to type one
        if domain(entity) == "alarm_control_panel":
            return not a.get("code_format") and bool(int(a.get("supported_features") or 0) & 7)
        if part == "knob" and domain(entity) == "media_player":
            return bool(int(a.get("supported_features") or 0) & 4)       # its volume can be set
        if part == "knob":
            return bool(int(a.get("supported_features") or 0) & 1)       # its speed can be set
        return True

    def choices(self, area: str) -> dict[str, list]:
        """For the panel: what there is to choose from, the room's own first."""
        here = set(self._areas.get(area, {}).get("entities", []))
        out = {}
        for part in KINDS:
            rows = [{"id": e, "name": t["name"], "here": e in here}
                    for e, t in self._things.items() if self.fits(part, e)]
            out[part] = sorted(rows, key=lambda r: (not r["here"], r["name"].lower()))
        return out

    def _found(self, area: str) -> dict:
        """The room as it is found, before anybody chose."""
        where = self._areas[area]
        here = [e for e in where["entities"]]

        def pick(part: str) -> list[str]:
            return [e for e in here if self.fits(part, e)]

        def groups(items: list[str]) -> list[str]:
            """A group stands for its lights, unless it is the whole room."""
            members = {e: set(self._things[e]["a"].get("entity_id") or []) & set(items) for e in items}
            whole = {e for e, m in members.items() if len(m) > 1 and len(m) >= len(items) - 1}
            inside = set().union(*(m for e, m in members.items() if e not in whole)) if members else set()
            return [e for e in items if e not in whole and e not in inside]

        def rank(entity: str) -> tuple:
            words = self._things[entity]["name"].lower().split()
            return (next((n for n, w in enumerate(SCENE_ORDER) if w in words), len(SCENE_ORDER)), words)

        name = where["name"]
        row = lambda e: {"id": e, "name": short(self._things[e]["name"], name)}  # noqa: E731
        knobs = sorted(pick("knob"), key=lambda e: domain(e) != "fan")
        scenes = sorted((e for e in pick("scenes") if domain(e) == "scene"), key=rank)
        return {"name": name, "lights": [row(e) for e in groups(pick("lights"))[:MAX_LIGHTS]],
                "knob": [{"id": e, "name": "Fan" if domain(e) == "fan" else "Speaker"} for e in knobs[:1]],
                "blinds": [{**r, "name": f"Blind {r['name']}" if r["name"].isdigit() else r["name"]}
                           for r in map(row, groups(pick("blinds"))[:MAX_BLINDS])], "lock": [], "switches": [],
                "scenes": [row(e) for e in scenes[:MAX_SCENES]], "more": [], "now": {}}

    def plan(self, area: str) -> dict:
        """The room as it was found, with what somebody chose in its place."""
        if area not in self._areas:
            raise HouseError("Home Assistant has no such room any more. Pick another in BRUH Cast.")
        plan = {**self._found(area), **self.chosen.get(area, {})}
        for part in KINDS:                          # a thing that has gone is left out, not kept as a hole
            plan[part] = [r for r in plan[part] if self.fits(part, r["id"])][:LIMITS[part]]
        return plan

    def may(self, area: str, entity: str) -> bool:
        """Whether this room's screens may work a thing, whatever a layout says."""
        plan = self.plan(area)
        if any(r["id"] == entity for part in KINDS for r in plan[part]):
            return True
        if any(row.get("run") == entity for row in plan["now"].values()):
            return True
        return entity in self._areas[area]["entities"] and domain(entity) in OWN and self.fits("more", entity)

    def allowed(self, area: str) -> dict[str, dict]:
        """Everything a layout of this room may work, its name and how it is."""
        out = {}
        for entity in sorted(self._things):
            if self.may(area, entity):
                thing = self._things[entity]
                out[entity] = {"name": thing["name"], "state": thing["s"]}
                if thing["a"].get("source_list"):
                    out[entity]["sources"] = thing["a"]["source_list"][:30]
        return out

    def choose(self, area: str, wanted) -> None:
        """An administrator's choice. None goes back to what is found."""
        if area not in self._areas:
            raise HouseError("Home Assistant has no such room.")
        self.turn += 1
        if wanted is None:
            self.chosen.pop(area, None)
            return
        if not isinstance(wanted, dict):
            raise HouseError("That was not understood.")
        out = {}
        if "name" in wanted:
            out["name"] = " ".join(str(wanted["name"]).split())[:40] or self._areas[area]["name"]
        for part in KINDS:
            if part not in wanted:
                continue
            rows = []
            for row in wanted[part] if isinstance(wanted[part], list) else []:
                entity = str((row or {}).get("id") if isinstance(row, dict) else "")
                if not ENTITY.match(entity) or not self.fits(part, entity):
                    raise HouseError(f"{entity[:80] or 'That'} cannot be one of the room's {part}.")
                name = " ".join(str(row.get("name") or "").split())[:30]
                rows.append({"id": entity, "name": name or short(self._things[entity]["name"], self._areas[area]["name"])})
            if len(rows) > LIMITS[part]:
                raise HouseError(f"There is room for {LIMITS[part]} there.")
            out[part] = rows
        if isinstance(wanted.get("now"), dict):
            out["now"] = {}
            for part in PARTS:
                row = wanted["now"].get(part)
                if not isinstance(row, dict):
                    continue
                run = str(row.get("run") or "")
                if run and not self.fits("scenes", run):
                    raise HouseError(f"{run[:80]} is not a scene or a script.")
                out["now"][part] = {"name": " ".join(str(row.get("name") or "").split())[:24] or PART_NAMES[part],
                                    "run": run, "blinds": row.get("blinds") if row.get("blinds") in ("open", "close") else ""}
        self.chosen[area] = {**self.chosen.get(area, {}), **out}

    # --------------------------------------------------------- what it shows

    def now(self, plan: dict, part: str) -> dict | None:
        """The key that changes with the time of day."""
        row = plan["now"].get(part)
        if row is None:
            run = next((s["id"] for want in PART_WANTS[part] for s in plan["scenes"]
                        if want in self._things[s["id"]]["name"].lower().split()), "")
            row = {"name": PART_NAMES[part], "run": run, "blinds": PART_BLINDS[part]}
        blinds = row["blinds"] if plan["blinds"] else ""
        if not row["run"] and not blinds:
            return None
        says = []
        if row["run"] in self._things:
            says.append(next((s["name"] for s in plan["scenes"] if s["id"] == row["run"]),
                             short(self._things[row["run"]]["name"], plan["name"])))
            if says[0].lower() == "off":
                says[0] = "Lights off"
        if blinds:
            says.append("blinds up" if blinds == "open" else "blinds down")
        sub = ", ".join(says)
        return {"name": row["name"], "run": row["run"], "blinds": blinds, "sub": sub[:1].upper() + sub[1:]}

    def item(self, entity: str) -> dict | None:
        """A thing as a screen moves it (surface.Item), or None when it has no place from 0 to 100."""
        a, kind = self._things[entity]["a"], domain(entity)
        out = {"id": entity, "name": self._things[entity]["name"][:40], "kind": kind}
        features = int(a.get("supported_features") or 0)
        if kind == "light":
            modes = set(a.get("supported_color_modes") or [])
            out.update(dim=bool(modes - {"onoff"}), warm="color_temp" in modes)
            low, high = a.get("min_color_temp_kelvin"), a.get("max_color_temp_kelvin")
            if out["warm"] and low and high and high > low:
                out["kelvin"] = [low, high]
        elif kind == "cover":
            out.update(kind="blind", dim=bool(features & 4), late=True)
        elif kind == "fan":
            if not features & 1:
                return None
            out["steps"] = max(1, min(20, round(100 / float(a.get("percentage_step") or 100 / 3))))
        elif kind == "media_player":
            if not features & 4:
                return None
            out.update(kind="volume", steps=20)
        elif kind == "climate":
            low, high = a.get("min_temp"), a.get("max_temp")
            if not features & 3 or low is None or high is None or high <= low:
                return None
            step = float(a.get("target_temp_step") or 1)
            out.update(low=low, high=high, unit="°", steps=max(1, min(200, round((high - low) / step))), late=True)
        elif kind in ("switch", "input_boolean"):
            out["kind"] = "switch"
        elif kind == "alarm_control_panel":
            out["kind"] = "alarm"
        elif kind != "lock":
            return None
        return out

    def shown(self, area: str, theme: str, part: str) -> dict:
        """The room as the first controls drew it, before there were layouts (their version 0.1)."""
        plan = self.plan(area)

        def item(row: dict) -> dict:
            return {**(self.item(row["id"]) or {"id": row["id"]}), "name": row["name"]}

        one = lambda rows: item(rows[0]) if rows else None  # noqa: E731
        key = self.now(plan, part)
        bolted = not plan["blinds"]          # the lower half holds blinds, or a bolt and switches
        return {"name": plan["name"], "lights": [item(r) for r in plan["lights"]], "knob": one(plan["knob"]),
                "blinds": [item(r) for r in plan["blinds"]], "lock": one(plan["lock"]) if bolted else None,
                "switches": [item(r) for r in plan["switches"]] if bolted else [],
                "scenes": [item(r) for r in plan["scenes"]],
                "now": {"id": "now", "name": key["name"], "sub": key["sub"]} if key else None, "theme": theme}

    def clock(self, at: time.struct_time) -> str:
        hour = at.tm_hour % 12 or 12 if self._clock12 else at.tm_hour
        return f"{hour}:{at.tm_min:02d}"

    def half(self, at: time.struct_time) -> str:
        return ("AM" if at.tm_hour < 12 else "PM") if self._clock12 else ""

    def date(self, at: time.struct_time) -> str:
        day, month = time.strftime("%A", at), time.strftime("%B", at)
        return f"{day}, {month} {at.tm_mday}" if self._clock12 else f"{day} {at.tm_mday} {month}"


def state(entity: str, row: dict | None) -> dict:
    """How a thing is, as a screen shows it (surface.State)."""
    if not row or row["s"] in GONE and domain(entity) not in ("scene", "script", "button", "input_button"):
        return {"v": 0, "gone": True}
    s, a, kind = row["s"], row["a"], domain(entity)
    if kind == "light":
        if s != "on":
            return {"v": 0}
        bright = a.get("brightness")
        out = {"v": 100 if bright is None else max(1, round(bright / 2.55))}
        low, high, kelvin = (a.get(k) for k in ("min_color_temp_kelvin", "max_color_temp_kelvin", "color_temp_kelvin"))
        if low and high and high > low and kelvin:
            out["w"] = round(min(max((high - kelvin) / (high - low), 0), 1), 3)
        return out
    if kind == "fan":
        return {"v": (100 if a.get("percentage") is None else a["percentage"]) if s == "on" else 0}
    if kind == "media_player":
        if a.get("volume_level") is None:
            return {"v": 0, "gone": True}
        return {"v": 0 if a.get("is_volume_muted") else round(a["volume_level"] * 100)}
    if kind == "cover":
        at = a.get("current_position")
        return {"v": 100 - at if at is not None else (100 if s in ("closed", "opening") else 0)}
    if kind == "lock":
        return {"v": 1 if s in ("locked", "unlocking") else 0}
    if kind == "climate":
        low, high, at = (a.get(k) for k in ("min_temp", "max_temp", "temperature"))
        if low is None or high is None or high <= low:
            return {"v": 0, "gone": True}
        whole = {"c": {
            "now": a.get("current_temperature"), "lo": a.get("target_temp_low") or low, "hi": a.get("target_temp_high") or high,
            "to": low if at is None else at, "min": low, "max": high, "step": float(a.get("target_temp_step") or 1),
            "mode": s, "doing": DOING.get(a.get("hvac_action"), ""), "modes": [m for m in a.get("hvac_modes") or [] if m in MODES]}}
        if at is None:
            return {"v": 0, "gone": True, **whole}      # it keeps between two, or is off: nothing for one fader to move
        return {"v": round(min(max((at - low) / (high - low), 0), 1) * 100, 2), **whole}
    if kind == "alarm_control_panel":
        return {"v": 0 if s == "disarmed" else 1}
    return {"v": 1 if s == "on" else 0}


DOING = {"heating": "Heating", "preheating": "Heating", "cooling": "Cooling", "idle": "Idle", "fan": "Fan", "drying": "Drying",
         "defrosting": "Defrosting", "off": "Off"}
MODES = ("off", "heat", "cool", "heat_cool", "auto")


def thermostat(asked: dict, row: dict | None) -> list[tuple[str, dict]]:
    """The actions for what was tapped on a thermostat: a mode it has, or temperatures in its range."""
    s, a = (row or {}).get("s"), (row or {}).get("a") or {}
    if "mode" in asked:
        if asked["mode"] not in MODES or asked["mode"] not in (a.get("hvac_modes") or []):
            raise HouseError("The thermostat has no such mode.")
        return [("climate.set_hvac_mode", {"hvac_mode": asked["mode"]})]
    low, high, step = a.get("min_temp"), a.get("max_temp"), float(a.get("target_temp_step") or 1)
    if low is None or high is None or s in GONE:
        raise HouseError("The thermostat does not answer.")

    def at(name: str) -> float:
        return round(min(max(round(number(asked[name], low, high) / step) * step, low), high), 2)
    if "lo" in asked or "hi" in asked:
        if "lo" not in asked or "hi" not in asked or not int(a.get("supported_features") or 0) & 2:
            raise HouseError("That was not understood.")
        cold, warm = at("lo"), at("hi")
        if cold >= warm:
            raise HouseError("The heat has to be set lower than the cooling.")
        return [("climate.set_temperature", {"target_temp_low": cold, "target_temp_high": warm})]
    return [("climate.set_temperature", {"temperature": at("to")})]


def arming(a: dict, how: str = "") -> str:
    """The action that turns an alarm on: the way asked for, or the first one it has."""
    ways, has = {"home": 1, "away": 2, "night": 4}, int(a.get("supported_features") or 0)
    how = how or next((w for w, bit in ways.items() if has & bit), "home")
    if how not in ways or not has & ways[how]:
        raise HouseError(f"The alarm has no {how[:20]!r}. It has {', '.join(w for w, bit in ways.items() if has & bit)}.")
    return f"alarm_control_panel.alarm_arm_{how}"


def doing(entity: str, asked: dict, row: dict | None) -> list[tuple[str, dict]]:
    """The actions for what a finger asked of a thing on its screen."""
    kind, a = domain(entity), (row or {}).get("a") or {}
    if kind == "climate" and asked.keys() & {"lo", "hi", "to", "mode"}:
        return thermostat(asked, row)
    v = number(asked["v"], 0, 100) if "v" in asked else None
    if kind == "light":
        data = {}
        if v == 0:
            return [("light.turn_off", {})]
        if v is not None and set(a.get("supported_color_modes") or []) - {"onoff"}:
            data["brightness_pct"] = max(1, round(v))
        low, high = a.get("min_color_temp_kelvin"), a.get("max_color_temp_kelvin")
        if "w" in asked and low and high:
            data["color_temp_kelvin"] = round(high - number(asked["w"], 0, 1) * (high - low))
        return [("light.turn_on", data)] if data or v is not None else []
    if v is None:
        return []
    if kind == "fan":
        return [("fan.set_percentage", {"percentage": round(v)})] if v else [("fan.turn_off", {})]
    if kind == "media_player":
        muted = [("media_player.volume_mute", {"is_volume_muted": False})] if v and a.get("is_volume_muted") else []
        return [*muted, ("media_player.volume_set", {"volume_level": round(v / 100, 2)})]
    if kind == "cover":
        if a.get("device_class") in OPENS_THE_HOUSE:
            raise HouseError("That is a way into the house, so a screen may not move it.")
        if int(a.get("supported_features") or 0) & 4:
            return [("cover.set_cover_position", {"position": 100 - round(v)})]
        return [("cover.close_cover" if v >= 50 else "cover.open_cover", {})]
    if kind == "lock":
        if v not in (0, 1):
            raise HouseError("That was not understood.")
        return [("lock.lock" if v else "lock.unlock", {})]
    if kind == "alarm_control_panel":
        if v not in (0, 1) or a.get("code_format"):
            raise HouseError("That was not understood.")
        return [(arming(a), {}) if v else ("alarm_control_panel.alarm_disarm", {})]
    if kind == "climate":
        low, high, step = a.get("min_temp"), a.get("max_temp"), float(a.get("target_temp_step") or 1)
        if low is None or high is None:
            return []
        at = low + round(v / 100 * (high - low) / step) * step
        return [("climate.set_temperature", {"temperature": round(min(at, high), 2)})]
    if kind in ("switch", "input_boolean"):
        return [(f"{kind}.turn_{'on' if v else 'off'}", {})]
    return []


def reading(row: dict | None) -> float:
    """How far along a thing is that is only read: a percentage, or on."""
    said = str((row or {}).get("s"))
    try:
        return round(min(max(float(said), 0), 100), 1) if said not in ("nan", "inf", "-inf") else 0
    except ValueError:
        return 100 if said in ("on", "open", "playing", "home", "unlocked", "heat", "cool", "active", "triggered", "arming", "pending") or said.startswith("armed_") else 0
