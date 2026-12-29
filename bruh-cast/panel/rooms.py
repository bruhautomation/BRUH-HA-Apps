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
         "switches": ("switch", "input_boolean"), "scenes": ("scene", "script")}
LIMITS = {"lights": MAX_LIGHTS, "knob": 1, "blinds": MAX_BLINDS, "lock": 1, "switches": MAX_SWITCHES,
          "scenes": MAX_SCENES}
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
        things = {s["entity_id"]: s.get("attributes") or {} for s in states}
        rooms = {a["area_id"]: {"name": a["name"], "entities": []} for a in areas}
        for row in listed.get("entities") or []:
            entity = row.get("ei", "")
            area = row.get("ai") or by_device.get(row.get("di"))
            if area in rooms and entity in things and not row.get("hb") and row.get("ec") is None:
                rooms[area]["entities"].append(entity)
        self._areas = rooms
        self._things = {e: {"name": str(a.get("friendly_name") or e), "a": a} for e, a in things.items()}
        self._at = time.monotonic()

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
        if part == "blinds":
            return a.get("device_class") not in OPENS_THE_HOUSE
        if part == "lock":
            return not a.get("code_format")          # there is nowhere to type one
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
                "scenes": [row(e) for e in scenes[:MAX_SCENES]], "now": {}}

    def plan(self, area: str) -> dict:
        """The room as it was found, with what somebody chose in its place."""
        if area not in self._areas:
            raise HouseError("Home Assistant has no such room any more. Pick another in BRUH Cast.")
        plan = {**self._found(area), **self.chosen.get(area, {})}
        for part in KINDS:                          # a thing that has gone is left out, not kept as a hole
            plan[part] = [r for r in plan[part] if self.fits(part, r["id"])][:LIMITS[part]]
        return plan

    def choose(self, area: str, wanted) -> None:
        """An administrator's choice. None goes back to what is found."""
        if area not in self._areas:
            raise HouseError("Home Assistant has no such room.")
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

    def shown(self, area: str, theme: str, part: str) -> dict:
        """The room as a screen draws it (surface.Room)."""
        plan = self.plan(area)

        def item(row: dict) -> dict:
            a = self._things[row["id"]]["a"]
            out = {"id": row["id"], "name": row["name"]}
            kind = domain(row["id"])
            if kind == "light":
                modes = set(a.get("supported_color_modes") or [])
                out.update(dim=bool(modes - {"onoff"}), warm="color_temp" in modes)
            elif kind == "cover":
                out["dim"] = bool(int(a.get("supported_features") or 0) & 4)
            elif kind == "fan":
                step = float(a.get("percentage_step") or 100 / 3)
                out.update(kind="fan", steps=max(1, min(20, round(100 / step))))
            elif kind == "media_player":
                out.update(kind="volume", steps=20)
            return out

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


def state(entity: str, row: dict | None) -> dict:
    """How a thing is, as a screen shows it (surface.State)."""
    if not row or row["s"] in GONE:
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
    return {"v": 1 if s == "on" else 0}


def doing(entity: str, asked: dict, row: dict | None) -> list[tuple[str, dict]]:
    """The actions for what a finger asked of a thing on its screen."""
    kind, a = domain(entity), (row or {}).get("a") or {}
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
    if kind in ("switch", "input_boolean"):
        return [(f"{kind}.turn_{'on' if v else 'off'}", {})]
    return []
