"""Igor: voice assistants and wall panels, managed over its app's own API.

Igor has no Home Assistant integration of its own, so these tools ask its
app on the add-ons' network, found through the Supervisor by slug tail AND
name (the siblings rule). The key is Igor's option `brain_key`, read from
the Supervisor for each tool call: it is never kept, logged, answered or put
in an error. `srv` is the server module (ha_mcp_server.py), whose checks these
tools use: the protected list, the tripwire, voice's limits and the camera rule.

**brAIn puts no protected thing on a screen that did not have it.** A panel is
a set of controls somebody presses later, where none of brAIn's checks stand,
so what a layout newly reaches is asked about when it is saved, given to a
screen or brought back by an undo.
"""
import base64
import contextlib
import json
import re
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import igor_kept

SLUG = "openigor"
NAMES = ("", "igor", "openigor")   # it was called OpenIgor before 0.3.8, and kept its slug
PORT = 8097
NOT_INSTALLED = (
    "Igor is not installed. It turns Echo devices and tablets into voice "
    "assistants and wall panels for Home Assistant, and is an app of its own.")
NO_KEY = (
    "Igor has not given out its key yet. Tell the user to restart Igor "
    "(Settings › Apps › Igor), or to update it first if it is older than 0.3.0.")
WRONG_KEY = (
    "Igor did not accept the key it gave out. Tell the user to restart "
    "Igor (Settings › Apps › Igor), which gives it out again.")
MOST_ANSWER = 32 * 1024 * 1024
UPDATE_WAIT_S = 290        # a new version is sent to a device over its Wi-Fi
MOST_ROWS = 40             # settings answered in full at once
LOOKS = ("auto", "gray", "day", "evening", "night", "medium", "dark")
SET_ACTIONS = ("settings", "rename", "update", "find", "add")
PANEL_ACTIONS = ("save", "give", "undo", "remove")

IGOR_TOOLS = [
    {
        "name": "igor_status",
        "description": (
            "Igor's voice assistants and wall panels: every device with its "
            "room, version, whether it can be reached, and the panel its screen "
            "shows; and every panel there is with the screens that show it. With "
            "device, that one's settings as well: all of them as key and value, "
            "or with about (a group such as night, voice or battery, or words "
            "from a setting's name) the matching ones in full, with what they "
            "mean and the choices. With waiting true, instead, the devices on the "
            "network that wait to be added, which takes some seconds. Look here "
            "before igor_set. Read-only."
        ),
        "inputSchema": {"type": "object", "properties": {
            "device": {"type": "string"},
            "about": {"type": "string"},
            "waiting": {"type": "boolean"}}},
    },
    {
        "name": "igor_set",
        "description": (
            "Change Igor devices when a person asks. devices are names as "
            "people say them (\"kitchen\"), ids, or [\"all\"]; room instead is "
            "every device in that room. When a name could be several, the answer "
            "names them: ask which. action settings: settings maps a key (or a "
            "setting's name) from igor_status to its new value, the same for "
            "every device named; a device without that setting is left out and "
            "the answer says so. Times are \"22:30\", switches true or false. "
            "For \"bigger\" or \"darker\", read what it is now with igor_status "
            "(about) first. A few changes by voice are asked about before they "
            "are made: the answer says what to ask, and confirm true goes with it "
            "only after the person said yes. igor_undo takes it back. "
            "action rename: one device, with name, move_to (a room Home "
            "Assistant has), or both. action update: brings it the app's "
            "version, which takes a minute or more, and it restarts. action "
            "find: it chimes or lights up, to tell which one it is. action add: "
            "brings one device that waits (igor_status with waiting) into Home "
            "Assistant, with move_to for its room; ask the person first, and "
            "pass confirm true only after they said yes. The answer says how it "
            "went on each device."
        ),
        "inputSchema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": list(SET_ACTIONS)},
            "devices": {"type": "array", "items": {"type": "string"}},
            "room": {"type": "string"},
            "settings": {"type": "object"},
            "name": {"type": "string"},
            "move_to": {"type": "string"},
            "confirm": {"type": "boolean"}},
            "required": ["action"]},
    },
    {
        "name": "igor_panel_guide",
        "description": (
            "How an Igor panel is written: its pages, the kinds of parts and "
            "what each takes, sizes and colors. Read it before you write or "
            "change a layout. Read-only."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "igor_panel",
        "description": (
            "Read an Igor panel, the pages a wall screen shows, as text "
            "(YAML). panel is its name, or the name of a screen that shows it. "
            "With room instead, a first layout made of what is in that room, "
            "which is not kept until igor_panel_save. Read-only."
        ),
        "inputSchema": {"type": "object", "properties": {
            "panel": {"type": "string"},
            "room": {"type": "string"}}},
    },
    {
        "name": "igor_panel_save",
        "description": (
            "Change what Igor's wall screens show, when a person asks. Read "
            "igor_panel and igor_panel_guide first, change only what was asked "
            "and keep the rest; look at igor_panel_picture before you save. "
            "action save: panel with the whole new text, or with old and new to "
            "replace one passage; name and look change those. Without panel it "
            "is a new one and needs name and text. screens are the devices to "
            "show it on as well. The screens change within seconds. action "
            "give: puts panel on screens, or panel \"none\" to take theirs away. "
            "action undo: panel goes back to what it was before its last "
            "change (igor_undo takes back the last thing you did instead). "
            "action remove: takes a panel away for good, and its "
            "screens then show none; ask the person first, and pass confirm "
            "true only after they said yes. Something on the homeowner's "
            "protected list is never newly put on a screen."
        ),
        "inputSchema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": list(PANEL_ACTIONS)},
            "panel": {"type": "string"},
            "name": {"type": "string"},
            "look": {"type": "string", "enum": list(LOOKS)},
            "text": {"type": "string"},
            "old": {"type": "string"},
            "new": {"type": "string"},
            "screens": {"type": "array", "items": {"type": "string"}},
            "confirm": {"type": "boolean"}},
            "required": ["action"]},
    },
    {
        "name": "igor_panel_picture",
        "description": (
            "A picture of an Igor panel. panel draws one page of a kept "
            "panel; text draws a layout that is not kept yet, so look at it "
            "before you save and fix what overlaps or is cut off. page counts "
            "from 1; tall draws it for a screen that stands upright. screen "
            "instead is what that device shows right now. Changes nothing."
        ),
        "inputSchema": {"type": "object", "properties": {
            "panel": {"type": "string"},
            "text": {"type": "string"},
            "page": {"type": "integer"},
            "tall": {"type": "boolean"},
            "screen": {"type": "string"}}},
    },
]
READS = frozenset({"igor_status", "igor_panel_guide", "igor_panel"})
ACTS = frozenset({"igor_set", "igor_panel_save", "igor_panel_picture"})
TOOL_NAMES = READS | ACTS


# What a voice agent is asked to have said yes to first: what makes a device stop
# hearing or finding the house, and what lets somebody hear, see or reach in. Each
# with the value that does it (None is any), and what to tell the person.
ASK_FIRST = {
    "voice.mute": (True, "it stops listening, and then only a touch, its button or typing to brAIn "
                         "turns the microphone on again"),
    "voice.word": (None, "it stops answering to the wake word it has now"),
    "voice.word2": (None, "its second wake word changes"),
    "house.agent": (None, "another assistant answers on it, which may not be able to change it back"),
    "house.agent2": (None, "another assistant answers to its second wake word"),
    "device.home": (None, "it looks for Home Assistant somewhere else, and is cut off when that is wrong"),
    "app.boot": (False, "it does not come back by itself after a restart"),
    "camera.on": (True, "its camera can be looked through"),
    "intercom.answer": ("auto", "other devices can listen in without anybody answering"),
    "bluetooth.pair": (True, "any phone nearby can pair with it for three minutes"),
    "bluetooth.forget": (True, "every phone has to be paired again"),
    "bluetooth.lend": (False, "Home Assistant loses the Bluetooth devices it reaches through it"),
}


class Refused(Exception):
    """A sentence for the person, in place of an answer."""

    def __init__(self, why, **more):
        super().__init__(why)
        self.more = more


class Unsure(Refused):
    """The words fit several things: a question for the person."""


class Late(Refused):
    """Igor was asked and did not answer in time."""


def answered(tool):
    """A tool whose refusals come back as {"error": sentence}."""
    def run(srv, **given):
        try:
            return tool(srv, **given)
        except Refused as no:
            return {"error": str(no), **no.more}
    run.__doc__ = tool.__doc__
    return run


# ------------------------------------------------------------- asking Igor

class _Stay(urllib.request.HTTPRedirectHandler):
    """The key goes to Igor and is never sent on elsewhere."""

    def redirect_request(self, *_args, **_kwargs):
        return None


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stay)


def _is_ours(row):
    slug = str(row.get("slug") or "")
    name = str(row.get("name") or "").strip().lower()
    return (slug == SLUG or slug.endswith("_" + SLUG)) and name in NAMES


class Igor:
    """Igor's app, for the length of one tool call."""

    def __init__(self, srv):
        listing = srv.ha_api_request("/addons")
        if not isinstance(listing, dict) or listing.get("error"):
            why = listing.get("error") if isinstance(listing, dict) else "no answer"
            raise Refused(f"The Supervisor could not be asked for Igor: {why}")
        rows = (listing.get("data") or {}).get("addons") or []
        row = next((r for r in rows if isinstance(r, dict) and _is_ours(r)), None)
        if row is None:
            raise Refused(NOT_INSTALLED)
        if row.get("state") != "started":
            raise Refused(f"Igor is installed but {row.get('state') or 'not running'}; "
                          "tell the user to start it (Settings › Apps › Igor).")
        info = srv.ha_api_request(f"/addons/{row['slug']}/info")
        if not isinstance(info, dict) or info.get("error"):
            raise Refused("The Supervisor did not say how Igor is reached.")
        info = info.get("data") or {}
        self._key = str((info.get("options") or {}).get("brain_key") or "").strip()
        if not self._key:
            raise Refused(NO_KEY)
        host = info.get("hostname") or str(row["slug"]).replace("_", "-")
        self._base = f"http://{host}:{PORT}"
        self._devices = self._panels = None
        self._uses = {}

    def ask(self, method, path, body=None, timeout=30, raw=False):
        """Igor's answer: JSON, or with raw its bytes. A refusal is raised."""
        data = json.dumps(body or {}).encode() if method == "POST" else None
        try:
            # Built in here: a key no header can hold would be named in the error.
            req = urllib.request.Request(
                self._base + path, data=data, method=method,
                headers={"Content-Type": "application/json",
                         "Authorization": f"Bearer {self._key}"})
            with _OPENER.open(req, timeout=timeout) as got:
                said = got.read(MOST_ANSWER + 1)
        except urllib.error.HTTPError as no:
            raise self._refusal(no) from None
        except Exception as no:  # noqa: BLE001 — every way of not answering is one
            if "timed out" in str(no).lower():
                raise Late(f"Igor did not answer within {timeout} seconds.") from None
            raise Refused(f"Igor did not answer ({type(no).__name__}).") from None
        if len(said) > MOST_ANSWER:
            raise Refused("Igor answered more than can be read.")
        if raw:
            return said
        if not said.strip():
            return {}
        try:
            return json.loads(said)
        except ValueError:
            raise Refused("Igor answered nothing readable.") from None

    def _refusal(self, no):
        if no.code == 401:
            return Refused(WRONG_KEY)
        try:
            said = json.loads(no.read(65536) or b"{}")
        except Exception:  # noqa: BLE001 — then only the number is known
            said = {}
        said = said if isinstance(said, dict) else {}
        why = str(said.get("error") or "").replace(self._key, "…").strip()
        if not why or (no.code == 404 and "not found" in why.lower()):
            why = (f"Igor refused it (HTTP {no.code}). It may be older than this "
                   "needs, or what was asked for is gone.")
        return Refused(why, **{k: said[k] for k in ("page", "part") if said.get(k)})

    def devices(self):
        if self._devices is None:
            said = self.ask("GET", "/api/devices", timeout=40)
            self.version = said.get("version")
            self._devices = [d for d in said.get("devices") or [] if isinstance(d, dict)]
        return self._devices

    def panels(self):
        if self._panels is None:
            said = self.ask("GET", "/api/panels?things=0")
            self._panels = [p for p in said.get("panels") or [] if isinstance(p, dict)]
        return self._panels

    def waiting(self):
        """The devices that can be added. What one is called is what it says of
        itself on the network, so it is one short line."""
        said = self.ask("GET", "/api/new", timeout=40)
        return [{k: " ".join(str(d.get(k) or "").split())[:60] for k in ("id", "name", "model")}
                for d in said.get("new") or [] if isinstance(d, dict) and d.get("id")]

    def uses(self, doc):
        """{every entity a layout shows or works, at any time of day}. An answer
        that is not one refuses: what cannot be checked is not kept."""
        key = json.dumps(doc, sort_keys=True)
        if key not in self._uses:
            said = self.ask("POST", "/api/panels/uses", {"doc": doc})
            said = [] if said is None else said      # how it says nothing at all
            if not isinstance(said, list):
                raise Refused("Igor did not say what the panel would reach, so it "
                              "could not be checked.")
            self._uses[key] = frozenset(str(e).lower() for e in said)
        return self._uses[key]


# ----------------------------------------------------- names as people say them

ARTICLES = frozenset({"the", "a", "my", "our"})
FILLER = ARTICLES | {"in", "on", "of", "igor", "openigor"}
KINDS = frozenset({"screen", "tablet", "device", "speaker", "display", "panel", "one",
                   "assistant", "satellite", "room", "s"})
EVERYONE = frozenset({"all", "everything", "everyone", "every device", "all devices",
                      "all of them"})


def _words(text, *drop):
    found = re.findall(r"\w+", str(text or "").lower())
    kept = [w for w in found if not any(w in d for d in drop)]
    return kept or found


def _named(row):
    return f"{row.get('name')}" + (f" in {row['room']}" if row.get("room") else "") \
        + f" (id {row.get('id')})"


def _one(rows, said, what):
    """The one row a name means. Two that fit is a question, never a guess."""
    raw = str(said or "").strip()
    if not raw:
        raise Refused(f"Name the {what} (igor_status lists them).")
    exact = [r for r in rows if raw == r.get("id")
             or (r.get("is") or {}).get("node") == raw]
    if not exact:
        exact = [r for r in rows if _words(r.get("name"), ARTICLES) == _words(raw, ARTICLES)]
    if len(exact) == 1:
        return exact[0]
    fits = exact
    for drop in ((FILLER,), (FILLER, KINDS)):
        if fits:
            break
        want = set(_words(raw, *drop))
        fits = [r for r in rows
                if want <= set(_words(f"{r.get('name')} {r.get('room') or ''}"))]
    if len(fits) == 1:
        return fits[0]
    if fits:
        raise Unsure(f"'{raw}' could be any of {', '.join(map(_named, fits))}. Ask the "
                      "person which one they mean, then name it by its id.")
    there = ", ".join(sorted(str(r.get("name")) for r in rows)) or "none"
    raise Refused(f"There is no {what} called '{raw}'. There are: {there}.")


def _listed(value):
    if isinstance(value, str):
        value = value.split(",")
    return [str(v).strip() for v in value or [] if str(v).strip()]


def _chosen(igor, names, room=""):
    """The devices somebody named, each once."""
    rows, names = igor.devices(), _listed(names)
    if room and names:
        raise Refused("Name the devices or the room, not both.")
    if room:
        want = _words(room, FILLER)
        out = [r for r in rows if want in (_words(r.get("room"), FILLER), [r.get("area")])]
        if not out:
            there = ", ".join(sorted({str(r["room"]) for r in rows if r.get("room")}))
            raise Refused(f"No Igor device is in a room called '{room}'. "
                          f"They are in: {there or 'no room yet'}.")
        return out
    if not names:
        raise Refused("Name the devices (igor_status lists them).")
    if any(n.lower() in EVERYONE for n in names):
        if not rows:
            raise Refused("Igor has no devices yet.")
        return list(rows)
    out = []
    for name in names:
        row = _one(rows, name, "device")
        if row not in out:
            out.append(row)
    return out


def _panel(igor, said):
    """A panel by its name, or by the name of a screen that shows it."""
    rows = igor.panels()
    try:
        return _one(rows, said, "panel")
    except Unsure:
        raise
    except Refused as no:
        try:
            device = _one(igor.devices(), said, "device")
        except Unsure:
            raise
        except Refused:
            raise no from None
        shown = _shown_by(igor, device)
        if shown is None:
            raise Refused(f"{device.get('name')} shows no panel. There are: "
                          + (", ".join(str(r.get("name")) for r in rows) or "none") + ".") from None
        return shown


def _node(device):
    return (device.get("is") or {}).get("node")


def _shown_by(igor, device):
    node = _node(device)
    return next((p for p in igor.panels() if node and node in (p.get("used") or [])), None)


def _shown_on(igor, panel):
    names = {_node(d): d.get("name") for d in igor.devices() if _node(d)}
    return [names.get(n) or f"{n} (cannot be reached now)" for n in panel.get("used") or []]


# --------------------------------------------------------------------- reading

def _settings(device):
    """[(group, setting)] of everything one device can be set to."""
    return [(g, s) for g in (device.get("is") or {}).get("groups") or []
            for s in g.get("settings") or []]


def _clock(minutes):
    return f"{int(minutes) // 60:02d}:{int(minutes) % 60:02d}"


def _value(setting):
    value = setting.get("value")
    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    return _clock(value) if setting.get("kind") == "time" and number else value


def _choices(setting):
    return {str(o.get("Value")): str(o.get("Name")) for o in setting.get("options") or []}


def _in_full(group, setting):
    out = {"key": setting.get("key"), "name": setting.get("name"),
           "group": group.get("name"), "value": _value(setting)}
    if setting.get("options"):
        out["choices"] = _choices(setting)
    if setting.get("kind") == "range":
        out.update({k: setting[k] for k in ("min", "max", "step", "unit", "stops")
                    if setting.get(k) not in (None, "")})
    elif setting.get("kind") in ("many", "time", "text", "color"):
        out["kind"] = setting["kind"]
    if setting.get("help"):
        out["help"] = setting["help"]
    if setting.get("when"):
        out["matters_when"] = setting["when"]
    return out


@answered
def igor_status(srv, device="", about="", waiting=False):
    """Every device and panel; with device, its settings too."""
    igor = Igor(srv)
    if waiting is True:
        return {"waiting": [{"id": d["id"], **{k: srv.untrusted(d[k]) for k in ("name", "model")
                                               if d[k]}} for d in igor.waiting()],
                "next": "igor_set with action add brings one into Home Assistant, when a person "
                        "asks. One that is missing is off, or not on this network yet."}
    rows = igor.devices()
    if str(device or "").strip():
        rows = [_one(rows, device, "device")]
    out = {"version": igor.version, "devices": []}
    for d in rows:
        is_, panel = d.get("is") or {}, _shown_by(igor, d)
        row = {"id": d.get("id"), "name": d.get("name"), "room": d.get("room") or None,
               "reachable": bool(is_)}
        if not is_:
            row["problem"] = d.get("problem") or "it does not answer"
        else:
            row.update(model=is_.get("model"), version=is_.get("version"),
                       screen=bool(is_.get("screen")))
            if row["screen"]:
                row["panel"] = panel.get("name") if panel else None
        if d.get("newer"):
            row["update_to"] = d["newer"]
        if d.get("going"):
            row["updating"] = d["going"]
        out["devices"].append(row)
    if not str(device or "").strip():
        if about:
            raise Refused("Name the device whose settings to look at.")
        out["panels"] = [{"id": p.get("id"), "name": p.get("name"),
                          "shown_on": _shown_on(igor, p)} for p in igor.panels()]
        return out
    found = _settings(rows[0])
    if not str(about or "").strip():
        out["settings"] = {}
        for group, setting in found:
            out["settings"].setdefault(group.get("id"), {})[setting.get("key")] = _value(setting)
        out["next"] = "Pass about (a group, or words from a name) for what they mean and take."
        return out
    want = _words(about, FILLER)
    hits = [(g, s) for g, s in found
            if want in (_words(g.get("id")), _words(g.get("name"))) or about == s.get("key")]
    hits = hits or [(g, s) for g, s in found
                    if set(want) <= set(_words(f"{g.get('name')} {s.get('name')} "
                                               f"{s.get('key')} {s.get('help')}"))]
    out["settings"] = [_in_full(g, s) for g, s in hits[:MOST_ROWS]]
    if len(hits) > MOST_ROWS:
        out["more"] = f"{len(hits) - MOST_ROWS} more match; use more words."
    if not hits:
        out["groups"] = sorted({str(g.get("id")) for g, _s in found})
    return out


# -------------------------------------------------------------------- changing

def _option(setting, said):
    """The value of the choice somebody named, by its value or its name."""
    there = _choices(setting)
    if not there or str(said) in there:
        return str(said)
    fits = [v for v, name in there.items() if _words(said) in (_words(v), _words(name))]
    if len(fits) == 1:
        return fits[0]
    raise Refused(f"{setting.get('name')} can be: "
                  + ", ".join(f"{v} ({n})" if n != v else v for v, n in there.items()) + ".")


def _as_kept(setting, said):
    """What somebody asked for as the setting keeps it. Igor bends a number
    that does not fit, so one is refused here instead."""
    kind, name = setting.get("kind"), setting.get("name")
    if kind == "switch":
        said = {"on": True, "true": True, "yes": True, "off": False, "false": False,
                "no": False}.get(str(said).strip().lower())
        if said is None:
            raise Refused(f"{name} is on or off.")
        return said
    if kind == "time":
        clock = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(said))
        if clock and int(clock[1]) < 24 and int(clock[2]) < 60:
            return int(clock[1]) * 60 + int(clock[2])
        raise Refused(f"{name} is a time such as 22:30.")
    if kind == "range":
        low, high = setting.get("min"), setting.get("max")
        try:
            number = float(said) if not isinstance(said, bool) else None
        except (TypeError, ValueError):
            number = None
        if number is None or not low <= number <= high:
            raise Refused(f"{name} goes from {low:g} to {high:g}"
                          f"{(' ' + str(setting.get('unit') or '')).rstrip()}.")
        step, stops = setting.get("step") or 0, setting.get("stops")
        # As the device rounds, so the answer says what it gets.
        if stops:
            number = min(stops, key=lambda stop: abs(stop - number))
        elif step:
            number = min(high, low + int((number - low) / step + 0.5) * step)
        return int(number) if number == int(number) else round(number, 6)
    if kind == "many":
        return ",".join(_option(setting, one) for one in _listed(said))
    if kind == "color" and re.fullmatch(r"#[0-9a-fA-F]{6}", str(said).strip()):
        return str(said).strip().lower()
    if kind in ("choice", "color"):
        return _option(setting, said)
    if not isinstance(said, (str, int, float)):
        raise Refused(f"{name} is words.")
    return str(said)


def _key(devices, said):
    """The key of the setting somebody named, on any of these devices."""
    names = {}
    for d in devices:
        for g, s in _settings(d):
            names.setdefault(s.get("key"), (g.get("name"), s.get("name")))
    if said in names:
        return said
    want = _words(said, FILLER)
    fits = [k for k, (_g, n) in names.items() if _words(n, FILLER) == want] or [
        k for k, (g, n) in names.items() if set(want) <= set(_words(f"{g} {n} {k}"))]
    if len(fits) == 1:
        return fits[0]
    if fits:
        raise Refused(f"'{said}' could be: " + ", ".join(
            f"{names[k][1]} in {names[k][0]} ({k})" for k in fits[:12])
            + ". Use the key of the one that was meant, and ask when you cannot tell.")
    raise Refused(f"There is no setting '{said}'. igor_status with a device and about finds them.")


def _change(srv, igor, devices, settings, confirm=False):
    if not isinstance(settings, dict) or not settings:
        raise Refused("Say what to change: settings maps a key from igor_status to its value.")
    here = [d for d in devices if d.get("is")]
    if not here:
        raise Refused("None of them can be reached now: " + "; ".join(
            f"{d.get('name')}: {d.get('problem') or 'it does not answer'}" for d in devices) + ".")
    # Everything is worked out before anything is sent, so that a wrong word
    # does not leave half of a change behind.
    asked, rows = {}, []
    for said, value in settings.items():
        key = _key(here, str(said))
        if key in asked:
            raise Refused(f"{key} is named twice.")
        if key in ("device.name", "device.room"):
            raise Refused("A device's name and room are changed with action rename.")
        asked[key] = value
    for d in devices:
        row = {"device": d.get("name"), "room": d.get("room") or None}
        rows.append((d, row, {}))
        if not d.get("is"):
            row["problem"] = d.get("problem") or "it does not answer"
            continue
        has = {s.get("key"): s for _g, s in _settings(d)}
        for key, value in asked.items():
            if key not in has:
                row.setdefault("has_no", []).append(key)
                continue
            if has[key].get("own") and len(devices) > 1:
                raise Refused(f"{has[key].get('name')} is each device's own. Change it on one "
                              "device at a time.")
            rows[-1][2][key] = _as_kept(has[key], value)
    _ask_first(srv, rows, confirm)
    changed, steps = _apply(igor, rows)
    out = {"changed": changed, "devices": [row for _d, row, _new in rows]}
    if not changed:
        return {"error": "Nothing was changed.", **out}
    names = {s.get("key"): s.get("name") for d in here for _g, s in _settings(d)}
    return _kept(srv, out, steps, "changed " + " and ".join(
        str(names.get(k) or k) for k in asked) + " on " + _those(steps, rows))


def _those(steps, rows):
    changed = {step.get("device") for step in steps}
    return ", ".join(str(d.get("name")) for d, *_ in rows if d.get("id") in changed)


def _kept(srv, out, steps, did):
    """The answer, with whether it can be taken back."""
    if steps:
        out["undo"] = ("igor_undo takes this back" if igor_kept.keep(srv._channel(), did, steps)
                       else "this could not be written down, so igor_undo cannot take it back")
    return out


def _risks(device, new):
    """What to tell a person before these values are set on a device."""
    has = {s.get("key"): s for _g, s in _settings(device)}
    return [f"{has[k].get('name')} on {device.get('name')}: {ASK_FIRST[k][1]}"
            for k, v in new.items() if k in ASK_FIRST and k in has
            and v != has[k].get("value") and ASK_FIRST[k][0] in (None, v)]


def _ask_first(srv, rows, confirm):
    """By voice, a change that can cut a device off or open it up waits for a yes:
    whoever is in the room can say it, and a word can be heard wrong."""
    risks = [r for d, _row, new in rows for r in _risks(d, new)]
    if risks and srv._is_voice() and confirm is not True:
        raise Refused("Nothing was changed yet. Tell the person what this does and ask if they "
                      "want it, and pass confirm true only when they say yes. " + "; ".join(risks) + ".")


def _apply(igor, rows):
    """Sets values that are checked already, and says in each row how it went:
    (how many devices changed, the steps an undo needs)."""
    send = {d["id"]: new for d, _row, new in rows if new}
    went = igor.ask("POST", "/api/apply", {"devices": send}, timeout=30) if send else {}
    # A device rounds to its own steps, so what it has now is asked for, not assumed.
    igor._devices, now = None, {}
    if send:
        with contextlib.suppress(Refused):
            now = {d.get("id"): {s.get("key"): s.get("value") for _g, s in _settings(d)}
                   for d in igor.devices() if d.get("is")}
    changed, steps = 0, []
    for d, row, new in rows:
        if not new:
            continue
        how = went.get(d["id"])
        if not isinstance(how, dict) or how.get("problem"):
            row["problem"] = (how or {}).get("problem") or "Igor did not say how it went"
            continue
        bad = how.get("bad") or {}
        if bad:
            row["refused"] = bad
        row["set"] = {k: v for k, v in new.items() if k not in bad}
        changed += bool(row["set"])
        was, got = {s.get("key"): s.get("value") for _g, s in _settings(d)}, now.get(d["id"]) or {}
        # One that still says the old value has only not heard yet.
        row["set"] = {k: got[k] if got.get(k) not in (None, was.get(k)) else v
                      for k, v in row["set"].items()}
        moved = {k: v for k, v in row["set"].items() if k in was and was[k] != v}
        if moved:
            steps.append({"do": "set", "device": d["id"], "after": moved,
                          "before": {k: was[k] for k in moved}})
    return changed, steps


def _areas(srv):
    """{area id: name}, or a refusal when Home Assistant will not say."""
    try:
        rows = srv._ws_command({"type": "config/area_registry/list"})
    except Exception:  # noqa: BLE001 — not answering is one answer here
        rows = None
    if not isinstance(rows, list):
        raise Refused("Home Assistant did not say which rooms there are.")
    return {r["area_id"]: str(r.get("name") or "") for r in rows
            if isinstance(r, dict) and r.get("area_id")}


def _room(srv, said):
    """(area id, name) of the one room somebody named. None is ever made."""
    areas = _areas(srv)
    fits = [a for a, n in areas.items() if said == a or _words(n) == _words(said)] or [
        a for a, n in areas.items() if _words(n, FILLER) == _words(said, FILLER)]
    if len(fits) != 1:
        raise Refused(f"Home Assistant has no one room called '{said}'. There are: "
                      + ", ".join(sorted(areas.values())) + ".")
    return fits[0], areas[fits[0]]


def _rename(srv, igor, devices, name, move_to):
    if len(devices) != 1:
        raise Refused("One device at a time gets a name or a room.")
    device, name = devices[0], " ".join(str(name or "").split())
    if not name and not str(move_to or "").strip():
        raise Refused("Say its new name, or the room to move it to (move_to).")
    area, room = device.get("area") or "", device.get("room") or ""
    if str(move_to or "").strip():
        area, room = _room(srv, move_to)
    igor.ask("POST", f"/api/name/{device['id']}", {"name": name or device.get("name"),
                                                   "room": area}, timeout=40)
    return _kept(srv, {"done": f"{device.get('name')} is now {name or device.get('name')}"
                               + (f" in {room}." if room else ".")},
                 [{"do": "name", "device": device["id"],
                   "before": [device.get("name"), device.get("area") or ""],
                   "after": [name or device.get("name"), area]}],
                 f"renamed or moved {device.get('name')}")


def _add(srv, igor, names, move_to, confirm):
    names, rows = _listed(names), igor.waiting()
    if len(names) != 1:
        raise Refused("Name the one device to add (igor_status with waiting lists them).")
    if not rows:
        raise Refused("No Igor device waits to be added. A new one has to be on, and on "
                      "the same network.")
    device = _one(rows, names[0], "device waiting")
    area, room = _room(srv, move_to) if str(move_to or "").strip() else ("", "")
    where = f" in {room}" if room else " in no room (move_to names one)"
    if confirm is not True:
        raise Refused(f"This adds {_named(device)}, {device['model'] or 'of an unknown kind'}, to "
                      f"Home Assistant{where}. Ask the person, and pass confirm true only when "
                      "they say yes.")
    try:
        igor.ask("POST", "/api/add", {"id": device["id"], "room": area}, timeout=90)
    except Late:
        raise Refused("It is not known whether it was added; look with igor_status before "
                      "trying again.") from None
    return {"done": f"{device['name']} is in Home Assistant now" + (f", in {room}." if room else ".")}


def _each(devices, do):
    """The same thing done on several devices at once, and how it went on each."""
    def one(device):
        try:
            return do(device)
        except Refused as no:
            return {"problem": str(no)}
    with ThreadPoolExecutor(4) as pool:
        rows = [{"device": d.get("name"), "room": d.get("room") or None, **how}
                for d, how in zip(devices, pool.map(one, devices))]
    out = {"devices": rows}
    return out if any("problem" not in r for r in rows) else {
        "error": "It did not work: " + "; ".join(
            f"{r['device']}: {r['problem']}" for r in rows), **out}


def _update(igor, device):
    if not device.get("is"):
        raise Refused(device.get("problem") or "it does not answer")
    if device.get("going"):
        return {"done": "a new version is on its way to it already"}
    if not device.get("newer"):
        return {"done": f"it has nothing newer to get ({device['is'].get('version')})"}
    try:
        igor.ask("POST", f"/api/update/{device['id']}", timeout=UPDATE_WAIT_S)
    except Late:
        raise Refused("the new version was not through after five minutes; look with "
                      "igor_status before trying again") from None
    return {"done": f"it has version {device['newer']} and restarts with it now"}


def _find(igor, device):
    igor.ask("POST", f"/api/find/{device['id']}")
    return {"done": "it was told to show itself"}


@answered
def igor_set(srv, action, devices=(), room="", settings=None, name="", move_to="",
             confirm=False):
    """Settings, name, room and version of devices, and which one is which."""
    action = str(action or "").strip().lower()
    if action not in SET_ACTIONS:
        raise Refused("action is one of " + ", ".join(SET_ACTIONS) + ".")
    igor = Igor(srv)
    if action == "add":
        return _add(srv, igor, devices, move_to or room, confirm)
    chosen = _chosen(igor, devices, room)
    if srv._is_voice() and len(chosen) > 1 and action in ("find", "update"):
        raise Refused("By voice, one device at a time: ask which one.")
    protected = srv._protected_target({"device_id": [d.get("id") for d in chosen]})
    if protected:
        raise Refused(srv.PROTECTED_REFUSAL.format(what=f"igor_set {action}", why=protected))
    if action == "settings":
        return _change(srv, igor, chosen, settings, confirm)
    if action == "rename":
        return _rename(srv, igor, chosen, name, move_to)
    if action == "update" and srv._is_voice() and confirm is not True:
        raise Refused(f"An update restarts {chosen[0].get('name')} and cannot be undone. Ask the "
                      "person, and pass confirm true only when they say yes.")
    return _each(chosen, lambda d: (_update if action == "update" else _find)(igor, d))


# --------------------------------------------------- what a layout can reach
# Igor says which entities a layout reaches (`Igor.uses`). It does not say
# which of them a finger works, nor in which room a layout is that names none,
# so `_worked` reads those two from the layout.

THING = re.compile(r"^([a-z_]+\.[a-z0-9_]{1,200})(?::[a-z0-9_]{1,60})?$")
BRACED = re.compile(r"\{([^{}]*)\}")
WORDS = ("name", "names", "sub", "text")        # read by people; only {x.y} is a thing
SHOWING = ("when", "lamp", "rooms", "heating")  # looked at, never pressed
SHOWS = frozenset({"header", "chart", "cameras", "weather", "calendar", "text", "icon",
                   "box", "circle", "arc", "line", "path"})
NOW = "now"      # `run: now` runs the room's own scene of the hour, and its blinds


def _worked(doc, name=""):
    """{(thing, how)}: everything a layout names, and whether it is only shown
    ("") or what kind of part, doing what, a finger works it with. So a lock
    that was shown and gets a slide is new, and one that is moved is not."""
    found = set()
    controls = doc.get("controls") if isinstance(doc, dict) else None
    controls = controls if isinstance(controls, dict) else {}

    def walk(node, how, words=False):
        if isinstance(node, dict):
            kind = str(node.get("kind") or "")
            if kind and how is not None:
                how = "" if kind in SHOWS else " ".join(
                    [kind, str(node.get("do") or ""),
                     json.dumps(controls[kind], sort_keys=True) if kind in controls else ""])
            elif node.get("do") and how:
                how = f"{how} {node['do']}"
            if str(node.get("run") or "").strip().lower() == NOW:
                # The room it is about, in the order Igor looks for one.
                rooms = "\n".join(str(r or "") for r in (doc.get("room"), name, doc.get("name")))
                found.add((f"{NOW}:{rooms}", how or NOW))
            for key, value in node.items():
                name_it(str(key), how)
                walk(value, None if key in SHOWING else how, key in WORDS)
        elif isinstance(node, list):
            for one in node:
                walk(one, how, words)
        elif isinstance(node, str):
            for inside in BRACED.findall(node):
                name_it(inside, None)
            if not words:
                for part in re.split(r"[,\s]+", node):
                    name_it(part, how)

    def name_it(text, how):
        thing = THING.match(text.strip().lower())
        if thing:
            found.add((thing[1], how or ""))

    walk(doc, "layout")
    return found


def _newly(srv, igor, doc, before, name="", was=""):
    """What a layout reaches that the one before it, called `was`, did not, or
    only showed."""
    had = _worked(before, was or name) if before else set()
    known = {thing for thing, _how in had} | (igor.uses(before) if before else set())
    new = set(igor.uses(doc)) - known
    for thing, how in _worked(doc, name) - had:
        if thing.startswith(NOW + ":"):
            new |= _of_the_hour(srv, igor, thing[len(NOW) + 1:])
        elif how or thing not in known:
            new.add(thing)
    return sorted(new)


def _of_the_hour(srv, igor, rooms):
    """What a key with `run: now` works in the first of these that is a room:
    Igor is asked about a layout with that room and that key alone, because
    a layout that names no room is in the one its panel is called after."""
    areas, area = _areas(srv), None
    for room in filter(str.strip, rooms.split("\n")):
        area = area or (room if room in areas else next(
            (a for a, n in sorted(areas.items()) if n.lower().split() == room.lower().split()),
            None))
    return igor.uses({"room": area, "pages": [{"name": "Now", "parts": [
        {"kind": "key", "at": [58, 98, 260, 130], "name": "Now", "run": NOW}]}]}) if area else set()


def _guarded(srv):
    return bool(srv.PROTECTED_ENTITIES or srv._honeytokens() or srv.EXPOSED_ONLY)


def _hold(srv, igor, doc, before, what, name="", was="", written=True):
    """Refuses a layout that newly reaches what brAIn may not act on, or that a
    voice agent wrote with something it may not see. Answers what else a layout
    somebody made before (not written) brings that voice may not see."""
    if not _guarded(srv):
        return []
    new = _newly(srv, igor, doc, before, name, was)
    if not new:
        return []
    named = {"entity_id": new}
    trip = srv._tripwire_refusal(SLUG, "panel", named)
    if trip:
        srv._report_tripwire(trip, "igor_panel_save")
        raise Refused(srv.HONEYTOKEN_REFUSAL.format(eid=trip))
    # A scene, a script or a group is asked about as the things behind it.
    kind, inside = srv._member_refusal("homeassistant", "turn_on", named) or ("", "")
    why = srv._protected_target(named) or (inside if kind != "exposure" else "")
    if why:
        raise Refused(srv.PROTECTED_REFUSAL.format(what=what, why=why)
                      + " A person can do it on Igor's own page. What was on the "
                        "panel before may stay as it is.")
    hidden = [e for e in new if not srv._entity_exposed(e)]
    if written and (hidden or kind == "exposure"):
        raise Refused(srv.UNEXPOSED_ACT.format(what=what, why=inside if not hidden else (
            f"{', '.join(hidden)} {'is' if len(hidden) == 1 else 'are'} not exposed to voice "
            "assistants in Home Assistant")))
    return hidden


# ---------------------------------------------------------------------- panels

@answered
def igor_panel_guide(srv):
    """How a layout is written, in Igor's own words."""
    said = Igor(srv).ask("GET", "/api/guide", raw=True).decode("utf-8", "replace")
    at = said.find("## The layout")
    return {"guide": said[at:] if at >= 0 else said,
            "next": "igor_panel reads one, igor_panel_picture draws text that is not kept "
                    "yet, igor_panel_save keeps it."}


@answered
def igor_panel(srv, panel="", room=""):
    """A panel's layout as text, or a first one for a room."""
    panel, room = str(panel or "").strip(), str(room or "").strip()
    if bool(panel) == bool(room):
        raise Refused("Name a panel to read, or a room to start one from.")
    igor = Igor(srv)
    if room:
        doc = igor.ask("POST", "/api/panels/starter", {"room": room})
        return {"text": igor.ask("POST", "/api/panels/text", {"doc": doc}), "kept": False,
                "next": "This is a start and is not kept. Locks, switches, cameras and alarms "
                        "are left out of it. igor_panel_save with name and text keeps it."}
    is_ = _panel(igor, panel)
    return {"id": is_.get("id"), "name": is_.get("name"), "look": is_.get("theme") or None,
            "shown_on": _shown_on(igor, is_), "can_undo": bool(is_.get("undo")),
            "text": igor.ask("POST", "/api/panels/text", {"id": is_.get("id")})}


def _screens(igor, names):
    out = _chosen(igor, names) if _listed(names) else []
    if any(n.lower() in EVERYONE for n in _listed(names)):
        out = [d for d in out if (d.get("is") or {}).get("screen")]
    for d in out:
        if not d.get("is"):
            raise Refused(f"{d.get('name')} cannot be reached now "
                          f"({d.get('problem') or 'it does not answer'}), so it cannot be given a panel.")
        if not d["is"].get("screen") or not _node(d):
            raise Refused(f"{d.get('name')} has no screen.")
    return out


def _give(igor, screens, panel_id, steps):
    """Puts a panel on screens; what did not work is said, not raised."""
    shown, failed = [], {}
    had = {_node(d): _shown_by(igor, d) or {} for d in screens}
    for d in screens:
        try:
            igor.ask("POST", "/api/panels/give", {"node": _node(d), "id": panel_id})
            shown.append(d.get("name"))
            was = had[_node(d)]
            if (was.get("id") or "") != (panel_id or ""):
                steps.append({"do": "give", "device": d.get("id"), "node": _node(d),
                              "before": was.get("id") or "", "after": panel_id or "",
                              "mark": igor_kept.mark(was.get("doc"))})
        except Refused as no:
            failed[str(d.get("name"))] = str(no)
    return {"screens": shown, **({"not_given": failed} if failed else {})}


def _save(srv, igor, panel, name, look, text, old, new, screens, confirm):
    is_ = _panel(igor, panel) if panel else None
    name, text = " ".join(str(name or "").split()), str(text or "")
    if old:
        if text.strip() or not is_:
            raise Refused("old and new change a panel that is kept; leave text out.")
        whole = igor.ask("POST", "/api/panels/text", {"id": is_["id"]})
        if whole.count(old) != 1:
            raise Refused(f"old is in the panel's text {whole.count(old)} times. It has to be "
                          "there once, exactly as igor_panel gives it.")
        text = whole.replace(old, str(new or ""))
    if not is_ and not (name and text.strip()):
        raise Refused("A new panel needs a name and its text (igor_panel with a room makes a "
                      "start). To change one, name the panel.")
    if is_ and not (text.strip() or name or look or screens):
        raise Refused("Say what to change: text, or old and new, name, look or screens.")
    if not is_ and any(_words(p.get("name")) == _words(name) for p in igor.panels()):
        raise Refused(f"There is a panel called {name} already. Pass it as panel to change it, "
                      "or use another name.")
    given = _screens(igor, screens)
    before = is_.get("doc") if is_ else None
    called = name or is_.get("name")
    if _guarded(srv):
        doc = igor.ask("POST", "/api/panels/read", {"text": text}) if text.strip() else before
        _hold(srv, igor, doc, before, "Saving this panel", called, (is_ or {}).get("name"))
    if is_:
        # A screen that is given it gets everything on it, new or not.
        _hold_give(srv, igor, is_, given, confirm)
    body = {"name": called, "theme": look or (is_ or {}).get("theme") or ""}
    if is_:
        body["id"] = is_["id"]
    if text.strip():
        body["text"] = text
    kept = igor.ask("POST", "/api/panels/save", body, timeout=60)
    panel = kept.get("panel") or {}
    out = {"done": f"{panel.get('name') or called} is kept.", "id": panel.get("id")}
    if kept.get("warn"):
        out["warning"] = kept["warn"]
    steps = []
    if not is_:
        steps.append({"do": "made", "panel": panel.get("id"), "after": _state(panel)})
    elif _state(panel) != _state(is_):
        steps.append({"do": "panel", "panel": is_["id"], "after": _state(panel)})
    went, on = _give(igor, given, panel.get("id"), steps), _shown_on(igor, panel)
    out["shown_on"] = on + [s for s in went.pop("screens") if s not in on]
    out.update(went)
    if not out["shown_on"]:
        out["next"] = "No screen shows it yet; give it to one when the person says which."
    return _kept(srv, out, steps, f"changed the panel {called}" if is_ else f"made the panel {called}")


def _state(panel):
    return igor_kept.mark(panel.get("doc"), panel.get("name"), panel.get("theme") or "")


def _hold_give(srv, igor, panel, screens, confirm=False):
    asks = {}
    for d in screens:
        if _node(d) not in (panel.get("used") or []):
            shown = _shown_by(igor, d) or {}
            hidden = _hold(srv, igor, panel.get("doc"), shown.get("doc"),
                           f"Putting {panel.get('name')} on {d.get('name')}",
                           panel.get("name"), shown.get("name"), written=False)
            if hidden:
                asks[str(d.get("name"))] = hidden
    if asks and confirm is not True:
        raise Refused(f"Nothing was changed yet. {panel.get('name')} has things on it that are not "
                      "exposed to voice assistants, and everybody at the screen could use them: "
                      + "; ".join(f"on {where} {', '.join(what)}" for where, what in asks.items())
                      + ". Tell the person, and pass confirm true only when they say yes.")


def _undo(srv, igor, is_):
    if not is_.get("undo"):
        raise Refused(f"There is nothing to undo on {is_.get('name')}.")
    back, what = is_.get("doc"), "Undoing this panel's last change"
    if _guarded(srv):
        back = igor.ask("POST", "/api/panels/before", {"id": is_["id"]})
        _hold(srv, igor, back, is_.get("doc"), what, is_.get("name"), written=False)
    now = igor.ask("POST", "/api/panels/undo", {"id": is_["id"]})
    try:
        # It can bring back an older name as well, which may be another room's,
        # and somebody may have changed the panel in between.
        if (now.get("doc"), now.get("name")) != (back, is_.get("name")):
            _hold(srv, igor, now.get("doc"), is_.get("doc"), what, now.get("name"), is_.get("name"),
                  written=False)
    except Refused as no:
        try:
            igor.ask("POST", "/api/panels/save", {
                "id": is_["id"], "name": is_.get("name"), "theme": is_.get("theme") or "",
                "doc": is_.get("doc")}, timeout=60)
        except Refused as also:
            raise Refused(f"{no} The panel was NOT put back as it was ({also}): tell the user "
                          "to look at it on Igor's page now.") from None
        raise
    return {"done": f"{now.get('name')} is as it was before its last change.",
            "shown_on": _shown_on(igor, now), "can_undo": bool(now.get("undo"))}


@answered
def igor_panel_save(srv, action, panel="", name="", look="", text="", old="", new="",
                    screens=(), confirm=False):
    """Keep a panel, put it on screens, take its last change back or remove it."""
    action, panel = str(action or "").strip().lower(), str(panel or "").strip()
    if action not in PANEL_ACTIONS:
        raise Refused("action is one of " + ", ".join(PANEL_ACTIONS) + ".")
    if look and look not in LOOKS:
        raise Refused("look is one of " + ", ".join(LOOKS) + ".")
    igor = Igor(srv)
    if action == "save":
        return _save(srv, igor, panel, name, look, text, old, new, screens, confirm)
    if not panel:
        raise Refused("Name the panel (igor_status lists them).")
    if action == "give":
        given = _screens(igor, screens)
        if not given:
            raise Refused("Name the screens to put it on.")
        if panel.lower() == "none":
            steps = []
            out = _give(igor, given, "", steps)
            return _kept(srv, {**out, "done": "They show no panel now."}, steps,
                         "took the panel off " + ", ".join(out["screens"])) if out["screens"] else {
                "error": "Nothing was changed.", **out}
        is_ = _panel(igor, panel)
        _hold_give(srv, igor, is_, given, confirm)
        steps = []
        out = _give(igor, given, is_["id"], steps)
        return _kept(srv, {"done": f"{is_.get('name')} is on them now.", **out}, steps,
                     f"put {is_.get('name')} on " + ", ".join(out["screens"])) if out["screens"] else {
            "error": "Nothing was changed.", **out}
    # Only its own name or id is enough to undo or remove a panel: "the kitchen
    # screen" says which screen, and other screens may show the same panel.
    is_ = _one(igor.panels(), panel, "panel")
    if action == "undo":
        return _undo(srv, igor, is_)
    on = _shown_on(igor, is_)
    if confirm is not True:
        raise Refused(f"Removing {is_.get('name')} cannot be undone"
                      + (f", and {', '.join(on)} would show no panel" if on else "")
                      + ". Ask the person, and pass confirm true only when they say yes.")
    igor.ask("POST", "/api/panels/remove", {"id": is_["id"]})
    return {"done": f"{is_.get('name')} is gone.", "showed_on": on}


@answered
def igor_panel_picture(srv, panel="", text="", page=1, tall=False, screen=""):
    """A page of a panel, or what a screen shows right now."""
    panel, screen = str(panel or "").strip(), str(screen or "").strip()
    if sum(map(bool, (panel, str(text or "").strip(), screen))) != 1:
        raise Refused("Pass one of panel, text or screen.")
    if screen and srv._camera_governed():
        raise Refused("A picture of a screen can show what a camera sees, so brAIn looks at one "
                      "only when a person asks in the chat or the terminal.")
    if screen and srv.EXPOSED_ONLY:
        raise Refused("By voice brAIn does not look at a screen itself: it can show more than is "
                      "exposed to voice assistants. Draw the panel instead (panel or text).")
    igor = Igor(srv)
    if screen:
        device = _screens(igor, [screen])[0]
        about, png = {"screen": device.get("name")}, igor.ask(
            "GET", f"/api/screen/{device['id']}", raw=True)
    else:
        try:
            page = max(1, int(page or 1))
        except (TypeError, ValueError):
            raise Refused("page is a number, from 1.") from None
        body = {"page": page, "w": 800 if tall else 1280, "h": 1280 if tall else 800}
        about = {"page": page}
        if panel:
            is_ = _panel(igor, panel)
            body["id"], about["panel"] = is_["id"], is_.get("name")
        else:
            body["text"], about["kept"] = str(text), False
        if srv.EXPOSED_ONLY:      # it is drawn with what everything is now
            doc = is_.get("doc") if panel else igor.ask("POST", "/api/panels/read", {"text": str(text)})
            if any(not srv._entity_exposed(e) for e in igor.uses(doc)):
                raise Refused("This panel shows things that are not exposed to voice assistants, so "
                              "brAIn does not look at it by voice. It can be changed all the same.")
        png = igor.ask("POST", "/api/panels/picture", body, timeout=60, raw=True)
    if not png.startswith(b"\x89PNG"):
        raise Refused("Igor sent no picture.")
    small, detail = srv._downscale_jpeg(png, 1280)
    kind = "image/png" if small.startswith(b"\x89PNG") else "image/jpeg"
    return {"_mcp_image": {"data": base64.b64encode(small).decode(), "mimeType": kind},
            **about, "image": detail}
