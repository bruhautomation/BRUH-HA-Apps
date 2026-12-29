"""What a screen of room controls may do in a house, whatever it sends."""
import asyncio
import importlib
import json
import pathlib
import sys
import time

import pytest

PANEL = pathlib.Path(__file__).resolve().parent.parent / "bruh-cast" / "panel"
KEEPS = "s" * 40

THINGS = {
    "light.lamp": ("bedroom", {"supported_color_modes": ["brightness"]}),
    "cover.blind": ("bedroom", {"supported_features": 15, "device_class": "shade"}),
    "cover.garage": ("bedroom", {"supported_features": 15, "device_class": "garage"}),
    "lock.front": ("bedroom", {}), "lock.code": ("bedroom", {"code_format": "number"}),
    "switch.heater": ("bedroom", {}), "scene.bedroom_off": ("bedroom", {}),
    "light.stove": ("kitchen", {"supported_color_modes": ["onoff"]}), "scene.kitchen_off": ("kitchen", {}),
}


class House:
    token, viewer_url = "t", "http://cast:8112"

    async def ask(self, *_):
        return ([{"area_id": a, "name": a.title()} for a in ("bedroom", "kitchen")], [],
                {"entities": [{"ei": e, "ai": a} for e, (a, _) in THINGS.items()]},
                [{"entity_id": e, "attributes": {**a, "friendly_name": e.split(".")[1]}} for e, (_, a) in THINGS.items()],
                {"country": "US"})

    def device_named(self, _name):
        return None


class Socket:
    def __init__(self):
        self.said = []

    async def send_json(self, line):
        self.said.append(line)


@pytest.fixture
def cast(tmp_path, monkeypatch):
    before = dict(sys.modules)
    for name in [n for n in sys.modules if (PANEL / f"{n}.py").exists()]:
        del sys.modules[name]
    monkeypatch.syspath_prepend(str(PANEL))
    yield importlib.import_module("controls"), tmp_path
    for name in set(sys.modules) - set(before):
        if (PANEL / f"{name}.py").exists():
            del sys.modules[name]
    sys.modules.update(before)


def bedroom(module, data):
    """The app, with one screen let in to the bedroom, and what it did."""
    class Hub:
        waiting = {}
    app, did = module.Controls(House(), Hub(), str(data)), []

    async def call(action, entity, **_data):
        did.append((action, entity))
    app.line.call = call
    session = module.Session({"id": "a", "name": "Show", "room": "bedroom"}, Socket(), {})
    return app, session, did


def sends(module, data, *lines, wanted=None):
    async def go():
        app, session, did = bedroom(module, data)
        await app.rooms.learn()
        if wanted:
            app.rooms.choose("bedroom", wanted)
        refused = []
        for line in lines:
            try:
                app.asked(session, line)
            except module.HouseError as err:
                refused.append(str(err))
            await asyncio.gather(*app._tasks)
        return did, refused + [s["note"] for s in session.ws.said if "note" in s]
    return asyncio.run(go())


def test_a_screen_reaches_its_own_room_and_nothing_else(cast, monkeypatch):
    module, data = cast
    monkeypatch.setattr(module, "GAP", 0)
    did, refused = sends(module, data, {"id": "light.lamp", "v": 40}, {"id": "scene.bedroom_off", "press": True})
    assert did == [("light.turn_on", "light.lamp"), ("scene.turn_on", "scene.bedroom_off")] and not refused
    did, refused = sends(module, data, {"id": "light.stove", "v": 100}, {"id": "scene.kitchen_off", "press": True},
                         {"id": "light.lamp", "press": True}, {"id": "homeassistant.restart", "press": True})
    assert did == [] and len(refused) == 4


def test_a_lock_a_switch_and_a_garage_are_not_found_by_themselves(cast, monkeypatch):
    module, data = cast
    monkeypatch.setattr(module, "GAP", 0)
    asks = [{"id": e, "v": 0} for e in ("lock.front", "switch.heater", "cover.garage")]
    assert sends(module, data, *asks)[0] == []
    chosen = {"lock": [{"id": "lock.front"}]}
    assert sends(module, data, *asks, wanted=chosen)[0] == [("lock.unlock", "lock.front")]
    for part, entity in (("blinds", "cover.garage"), ("lock", "lock.code"), ("lights", "lock.front"),
                         ("scenes", "light.lamp")):
        with pytest.raises(module.HouseError):
            sends(module, data, wanted={part: [{"id": entity}]})


def test_a_screen_nobody_let_in_gets_a_code_and_does_nothing(cast):
    module, data = cast
    screens = importlib.import_module("screens")

    class Asks(Socket):
        """It sends its hello, then a command at once, then hangs up."""
        lines = [json.dumps({"secret": KEEPS, "name": "Show"}), json.dumps({"id": "light.lamp", "v": 100})]

        async def receive(self, timeout=None):
            from types import SimpleNamespace
            import aiohttp
            kind = aiohttp.WSMsgType.TEXT if self.lines else aiohttp.WSMsgType.CLOSED
            return SimpleNamespace(type=kind, data=self.lines.pop(0) if self.lines else None)

    async def go():
        app, _, did = bedroom(module, data)
        app.hub = hub = screens.Hub(House(), None, str(data), 1)
        ws = Asks()
        await app.serve(ws)
        code = ws.said[0]["code"]
        assert ws.said == [{"code": code, "house": True}] and not did
        # The code opens it to a person who read it, and only its hash is kept.
        assert await app.approve("000000" if code != "000000" else "111111") is None
        assert not app.known and code in hub.waiting
        hub.waiting[code]["seen"] = time.time() - 3600
        with pytest.raises(module.HouseError):
            await app.approve(code)
        hub.waiting[code]["seen"] = time.time()
        assert (await app.approve(code, room="Bedroom"))["room"] == "bedroom"
        assert app.by_secret(KEEPS) and not app.by_secret(KEEPS[1:])
        assert KEEPS not in (data / "secrets" / "controls.json").read_text()
    asyncio.run(go())
