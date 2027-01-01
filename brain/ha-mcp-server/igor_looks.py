"""Igor's faces, themes and sounds, and taking back whatever brAIn changed there.

A face is a home screen or a screensaver, a theme the colors of everything, and a
sound one a person described as notes. All of it is data that Igor itself checks and draws.
They live on each device, so a change is made on the devices that were named. `igor_tools`
holds the rest of Igor, and how its app is asked.
"""
import base64
import json
import re

import igor_kept
import igor_tools as base
from igor_tools import Refused, Unsure, answered

KINDS = ("face", "theme", "sounds", "panel")
USES = {"home": "home.style", "screensaver": "saver.kind", "night": "night.saver"}
MOMENTS = ("tap", "let", "swipe", "step", "heard", "done", "sorry", "timer", "announce", "call",
           "open", "close", "mute", "unmute", "note", "battery", "lost", "back", "start")
SHOWS = ("home", "saver", "night", "weather", "calendar")
LOOK_ACTIONS = ("use", "save", "sounds", "remove")
NEWER = ("This Igor cannot be asked about faces, themes and sounds yet. That needs Igor 0.9.17: tell "
         "the user to update it (Settings › Apps › Igor), and then its devices.")

LOOK_TOOLS = [
    {
        "name": "igor_look",
        "description": (
            "Faces (home screens and screensavers), themes (the colors of everything) "
            "and sounds for Igor's devices. Without anything: the gallery to choose "
            "from; with device also the ones on it. With name: that one as text, from "
            "the device if it is there. guide (faces, themes or sounds): how one is "
            "written; read it before you write or change one. Igor's built-in clocks, "
            "colors and sounds are settings: igor_status with about. Read-only."
        ),
        "inputSchema": {"type": "object", "properties": {
            "device": {"type": "string"},
            "name": {"type": "string"},
            "guide": {"type": "string", "enum": ["faces", "themes", "sounds"]}}},
    },
    {
        "name": "igor_look_save",
        "description": (
            "Put a face, theme or sound on Igor devices, change one or make one, when a "
            "person asks. devices or room as in igor_set. action use: name is one from "
            "igor_look (a face, a theme or a set of sounds); use_for says where a face "
            "goes: home, screensaver or night. action save: change one with name and "
            "old and new (one passage of its text, exactly as igor_look gives it) or "
            "the whole text; or make a new one with kind, name and text. It is put in "
            "use too. Look at igor_look_picture first. action sounds: notes maps a "
            "moment (" + ", ".join(MOMENTS) + ") to notes such as \"E6 0 .5, B6 .1 .7\": "
            "each its name, when it begins and how long it sounds, in seconds; name "
            "and voice (" + ", ".join(igor_kept.VOICES) + ") for the sound. action remove: "
            "takes one off the devices for good; ask the person first, and pass confirm "
            "true only after they said yes. igor_undo takes the rest back."
        ),
        "inputSchema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": list(LOOK_ACTIONS)},
            "devices": {"type": "array", "items": {"type": "string"}},
            "room": {"type": "string"},
            "name": {"type": "string"},
            "kind": {"type": "string", "enum": ["face", "theme"]},
            "use_for": {"type": "array", "items": {"type": "string", "enum": list(USES)}},
            "text": {"type": "string"},
            "old": {"type": "string"},
            "new": {"type": "string"},
            "notes": {"type": "object"},
            "voice": {"type": "string", "enum": list(igor_kept.VOICES)},
            "confirm": {"type": "boolean"}},
            "required": ["action"]},
    },
    {
        "name": "igor_look_picture",
        "description": (
            "A picture of a face or theme as it would look on an Igor device, with a "
            "made-up home on it. name is one from igor_look; with old and new, or text "
            "(and kind for a new one), as it would be after that change. show is home, "
            "saver, night, weather or calendar. Changes nothing."
        ),
        "inputSchema": {"type": "object", "properties": {
            "device": {"type": "string"},
            "name": {"type": "string"},
            "kind": {"type": "string", "enum": ["face", "theme"]},
            "text": {"type": "string"},
            "old": {"type": "string"},
            "new": {"type": "string"},
            "show": {"type": "string", "enum": list(SHOWS)}},
            "required": ["device"]},
    },
    {
        "name": "igor_undo",
        "description": (
            "Take back what you changed on Igor: settings, a panel or a part of it, which "
            "panel a screen shows, a face, theme or sound, a name or room. \"Undo that\", "
            "\"put it back\". Without anything it is the last change; device or panel "
            "takes back the last one there. Again takes back the one before. list true "
            "only says what can be taken back. What somebody changed since is left."
        ),
        "inputSchema": {"type": "object", "properties": {
            "device": {"type": "string"},
            "panel": {"type": "string"},
            "list": {"type": "boolean"},
            "confirm": {"type": "boolean"}}},
    },
]
TOOLS = [*base.IGOR_TOOLS, *LOOK_TOOLS]
READS = base.READS | {"igor_look"}
ACTS = base.ACTS | {"igor_look_save", "igor_look_picture", "igor_undo"}
TOOL_NAMES = READS | ACTS


# ------------------------------------------------------------------- reading

def _ask(igor, method, path, body=None, **more):
    """A question only a newer Igor knows."""
    try:
        return igor.ask(method, path, body, **more)
    except Refused as no:
        said = str(no)
        if "404 page not found" in said:        # the device's own words, from before it knew faces
            raise Refused("this device is too old for faces, themes and sounds of one's own. "
                          "Updating it (igor_set with action update) helps.") from None
        raise (Refused(NEWER) if "(HTTP 404)" in said else no) from None


def _text(doc):
    """A face or theme as text, one part to a line, so a passage can be named."""
    out = []
    for key, value in doc.items():
        if isinstance(value, list) and value and isinstance(value[0], dict):
            rows = ",\n".join("    " + json.dumps(v, ensure_ascii=False) for v in value)
            out.append(f"  {json.dumps(key)}: [\n{rows}\n  ]")
        else:
            out.append(f"  {json.dumps(key)}: {json.dumps(value, ensure_ascii=False)}")
    return "{\n" + ",\n".join(out) + "\n}"


def _gallery(igor):
    return [g for g in _ask(igor, "GET", "/api/gallery").get("gallery") or [] if isinstance(g, dict)]


def _looks(igor, device):
    """The faces and themes on one device."""
    if not device.get("is"):
        raise Refused(f"{device.get('name')} cannot be reached now "
                      f"({device.get('problem') or 'it does not answer'}).")
    if not device["is"].get("screen"):
        return []
    said = _ask(igor, "GET", f"/api/looks/{device['id']}").get("looks") or {}
    return [{"id": i, **row} for i, row in sorted(said.items())]


def _find(igor, device, name):
    """(the one a name means, whether it is on the device). Its own come first."""
    gallery = [g for g in _gallery(igor) if g.get("kind") != "panel"]
    own = _looks(igor, device)
    for rows, here in ((own, True), (gallery, False)):
        try:
            return base._one(rows, name, "face, theme or set of sounds"), here
        except Unsure:
            raise
        except Refused:
            pass
    there = ", ".join(sorted({str(r.get("name")) for r in own + gallery})) or "none"
    raise Refused(f"There is no face, theme or set of sounds called '{name}'. There are: {there}. "
                  "Igor's built-in clocks, colors and sounds are settings (igor_status with about).")


def _doc(igor, device, row, here):
    if here:
        return _ask(igor, "GET", f"/api/looks/{device['id']}/{row['id']}").get("doc") or {}
    return _ask(igor, "GET", f"/api/gallery/{row['kind']}/{row['id']}").get("doc") or {}


@answered
def igor_look(srv, device="", name="", guide=""):
    """The gallery, what a device has, one of them, or how one is written."""
    igor = base.Igor(srv)
    if guide:
        if guide not in ("faces", "themes", "sounds"):
            raise Refused("guide is faces, themes or sounds.")
        return {"guide": _ask(igor, "GET", f"/api/guide/{guide}", raw=True).decode("utf-8", "replace"),
                "next": "igor_look_picture draws text that is not kept yet, and igor_look_save "
                        "keeps it. What is said there about igor.py and folders is not needed here."}
    one = base._one(igor.devices(), device, "device") if str(device or "").strip() else None
    if not str(name or "").strip():
        out = {"gallery": [{k: g.get(k) for k in ("kind", "name", "about", "use") if g.get(k)}
                           for g in _gallery(igor)]}
        if one:
            out["on_device"] = [{k: r.get(k) for k in ("kind", "id", "name", "use") if r.get(k)}
                                for r in _looks(igor, one)]
        return out
    if one:
        row, here = _find(igor, one, name)
    else:
        row, here = base._one(_gallery(igor), name, "thing in the gallery"), False
    if row.get("kind") == "panel":
        return {"kind": "panel", "name": row.get("name"), "text": _ask(
            igor, "GET", f"/api/gallery/panel/{row['id']}").get("text"),
            "next": "Put this home's own things in it, and keep it with igor_panel_save."}
    return {"kind": row.get("kind"), "name": row.get("name"), "on_device": here,
            "text": _text(_doc(igor, one, row, here))}


# ------------------------------------------------------------------- changing

def _parsed(text):
    try:
        doc = json.loads(text)
    except ValueError as no:
        raise Refused(f"The text is not JSON: {no}.") from None
    if not isinstance(doc, dict):
        raise Refused("The text has to be one JSON object, as igor_look gives it.")
    return doc


def _wanted(igor, device, name, kind, text, old, new):
    """What a device is to get: {kind, id, like, doc}. Without a change, no doc."""
    name, text = " ".join(str(name or "").split()), str(text or "")
    if old and text.strip():
        raise Refused("old and new change one that is there; leave text out.")
    if not name:
        raise Refused("Name it (igor_look lists them), or give a new one a name.")
    try:
        row, here = _find(igor, device, name)
    except Unsure:
        raise
    except Refused:
        if old or not text.strip():
            raise
        row = None
    if row is None or (kind and row.get("kind") != kind):
        if not text.strip() or kind not in ("face", "theme"):
            raise Refused("A new one needs its kind (face or theme), name and text.")
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:36] or kind
        doc = _parsed(text)
        taken = {r["id"] for r in _looks(igor, device)}
        return {"kind": kind, "doc": {**doc, "name": doc.get("name") or name},
                "id": next(i for i in (f"own-{slug}", *(f"own-{slug}-{n}" for n in range(2, 40)))
                           if i not in taken)}
    if row.get("kind") == "sounds":
        raise Refused("A set of sounds is put on with action use, and single ones are made with "
                      "action sounds.")
    out = {"kind": row["kind"], "id": row["id"] if here else "own-" + row["id"], "like": row["id"]}
    if old:
        whole = _text(_doc(igor, device, row, here))
        if whole.count(old) != 1:
            raise Refused(f"old is in the text {whole.count(old)} times. It has to be there once, "
                          "exactly as igor_look gives it.")
        out["doc"] = _parsed(whole.replace(old, str(new or "")))
    elif text.strip():
        out["doc"] = _parsed(text)
    return out


def _put(igor, device, want, use_for, chosen):
    """One face or theme on one device, and the settings that use it."""
    had = {r["id"]: r for r in _looks(igor, device)}
    is_ = device["is"]
    if not is_.get("screen"):
        raise Refused("it has no screen")
    before = _doc(igor, device, had[want["id"]], True) if want["id"] in had else None
    got = _ask(igor, "POST", f"/api/looks/{device['id']}", want, timeout=90)
    steps = []
    if got.get("colors", True):
        now = _ask(igor, "GET", f"/api/looks/{device['id']}/{got['id']}").get("doc")
        if now != before:
            steps.append({"do": "look", "device": device["id"], "look": got["id"],
                          "kind": got.get("kind"), "before": before, "after": igor_kept.mark(now)})
    values = {s.get("key"): s.get("value") for _g, s in base._settings(device)}
    if want["kind"] == "theme":
        new = dict(got.get("settings") or {})
        if got.get("colors"):
            new["look.theme"] = got["id"]
    else:
        can = got.get("use") or []
        fits = {"home": "home" in can, "screensaver": "screensaver" in can, "night": "screensaver" in can}
        # A change to one that is in use stays where it is.
        if not use_for and want.get("doc") and got["id"] in {values.get(k) for k in USES.values()}:
            uses = []
        else:
            uses = use_for or can
        wrong = [u for u in uses if not fits.get(u)]
        if wrong:
            raise Refused(f"{got.get('name')} is for {' and '.join(can)} only", steps=steps)
        new = {USES[u]: got["id"] for u in uses if u in USES}
        if "screensaver" in uses:
            new["saver.on"] = True
    chosen.append((device, {"device": device.get("name"), "room": device.get("room") or None,
                            "look": got.get("name")}, {k: v for k, v in new.items() if k in values}))
    return steps


def _everywhere(srv, igor, devices, did, do):
    """Does it on each device, chooses it there, and writes it all down as one change."""
    steps, chosen, failed = [], [], []
    for device in devices:
        try:
            if not device.get("is"):
                raise Refused(device.get("problem") or "it does not answer")
            steps += do(device, chosen)
        except Refused as no:
            steps += no.more.pop("steps", [])
            failed.append({"device": device.get("name"), "problem": str(no)})
    try:
        _count, more = base._apply(igor, chosen)
        steps += more
    except Refused as no:
        failed += [{"device": row["device"], "problem": str(no)} for _d, row, _n in chosen]
        chosen = []
    out = {"devices": [row for _d, row, _n in chosen] + failed}
    good = [row for _d, row, _n in chosen if not row.get("problem")]
    if not good:
        out = {"error": "It did not work: " + "; ".join(
            f"{r['device']}: {r.get('problem')}" for r in out["devices"]), **out}
    return base._kept(srv, out, steps, did)


def _sounds(igor, name, notes, voice):
    """{setting: sound id} for notes somebody asked for."""
    if not isinstance(notes, dict) or not notes:
        raise Refused("notes maps a moment to its notes, such as {\"timer\": \"E6 0 .5, B6 .2 .8\"}.")
    made, name = {}, " ".join(str(name or "").split())[:40] or "From brAIn"
    for when, played in notes.items():
        if when not in MOMENTS:
            raise Refused(f"There is no sound for '{when}'. There are: {', '.join(MOMENTS)}.")
        try:
            made[when] = igor_kept.sound(played, voice or "bell")
        except ValueError as no:
            raise Refused(f"The sound for {when}: {no}.") from None
    return {f"sound.{when}": _ask(igor, "POST", "/api/sounds", {
        "name": f"{name}: {when}", "wav": base64.b64encode(wav).decode()}, timeout=90)["id"]
        for when, wav in made.items()}


def _sounding(new):
    def do(device, chosen):
        has = {s.get("key") for _g, s in base._settings(device)}
        fits = {k: v for k, v in new.items() if k in has}
        if not fits:
            raise Refused("it makes none of these sounds")
        # A sound that is switched off is not one anybody asked for.
        if "voice.sound" in has and fits.keys() & {"sound.heard", "sound.done"}:
            fits["voice.sound"] = True
        if "sound.click" in has and fits.keys() & {"sound.tap", "sound.let", "sound.swipe"}:
            fits["sound.click"] = True
        chosen.append((device, {"device": device.get("name"), "room": device.get("room") or None}, fits))
        return []
    return do


@answered
def igor_look_save(srv, action, devices=(), room="", name="", kind="", use_for=(), text="", old="",
                   new="", notes=None, voice="", confirm=False):
    """Use, change, make or remove a face, a theme or sounds."""
    action = str(action or "").strip().lower()
    if action not in LOOK_ACTIONS:
        raise Refused("action is one of " + ", ".join(LOOK_ACTIONS) + ".")
    use_for = base._listed(use_for)
    if [u for u in use_for if u not in USES]:
        raise Refused("use_for is " + ", ".join(USES) + ".")
    igor = base.Igor(srv)
    chosen = base._chosen(igor, devices, room)
    protected = srv._protected_target({"device_id": [d.get("id") for d in chosen]})
    if protected:
        raise Refused(srv.PROTECTED_REFUSAL.format(what=f"igor_look_save {action}", why=protected))
    here = [d for d in chosen if d.get("is")]
    if not here:
        raise Refused("None of them can be reached now.")
    if action == "sounds":
        return _everywhere(srv, igor, chosen, f"made the sounds {name or 'from notes'}",
                           _sounding(_sounds(igor, name, notes, voice)))
    if action == "remove":
        return _remove(igor, here, name, confirm)
    if action == "use":
        if text or old:
            raise Refused("action save changes one.")
        row, _here = _find(igor, here[0], name)
        if row.get("kind") == "sounds":
            got = _ask(igor, "POST", f"/api/gallery/sounds/{row['id']}", {}, timeout=90)
            return _everywhere(srv, igor, chosen, f"put the sounds {row.get('name')} on",
                               _sounding(got.get("set") or {}))
    elif not (str(text or "").strip() or old):
        raise Refused("Say what to change: old and new, or text.")
    return _everywhere(
        srv, igor, chosen, f"{'put' if action == 'use' else 'changed'} the look {name}",
        lambda device, all_: _put(igor, device, _wanted(igor, device, name, kind, text, old, new),
                                  use_for, all_))


def _remove(igor, devices, name, confirm):
    found = []
    for device in devices:
        own = _looks(igor, device)
        try:
            found.append((device, base._one(own, name, "face or theme on it")))
        except Unsure:
            raise
        except Refused:
            continue
    if not found:
        raise Refused(f"None of these devices has a face or theme called '{name}'. What is in the "
                      "gallery only cannot be removed.")
    where = ", ".join(str(d.get("name")) for d, _r in found)
    if confirm is not True:
        raise Refused(f"Removing {found[0][1].get('name')} from {where} cannot be undone. Ask the "
                      "person, and pass confirm true only when they say yes.")
    for device, row in found:
        _ask(igor, "POST", f"/api/looks/{device['id']}", {"id": row["id"], "gone": True})
    return {"done": f"{found[0][1].get('name')} is gone from {where}."}


@answered
def igor_look_picture(srv, device, name="", kind="", text="", old="", new="", show="home"):
    """How a face or theme would look on a device, with a made-up home."""
    show = str(show or "home")
    if show not in SHOWS:
        raise Refused("show is one of " + ", ".join(SHOWS) + ".")
    igor = base.Igor(srv)
    one = base._one(igor.devices(), device, "device")
    if not (one.get("is") or {}).get("screen"):
        raise Refused(f"{one.get('name')} has no screen, or cannot be reached now.")
    want = _wanted(igor, one, name or "New", kind, text, old, new)
    png = _ask(igor, "POST", f"/api/looks/{one['id']}/picture", {**want, "show": show},
               timeout=60, raw=True)
    if not png.startswith(b"\x89PNG"):
        raise Refused("Igor sent no picture.")
    small, detail = srv._downscale_jpeg(png, 1280)
    mime = "image/png" if small.startswith(b"\x89PNG") else "image/jpeg"
    return {"_mcp_image": {"data": base64.b64encode(small).decode(), "mimeType": mime},
            "on": one.get("name"), "kept": not want.get("doc"), "image": detail}


# ------------------------------------------------------------------ taking back

def _undo_set(srv, igor, step, device, confirm):
    now = {s.get("key"): s.get("value") for _g, s in base._settings(device)}
    back = {k: v for k, v in step["before"].items() if now.get(k) == step["after"].get(k)}
    left = [k for k in step["before"] if k not in back]
    row = {"device": device.get("name")}
    if back:
        base._ask_first(srv, [(device, row, back)], confirm)
        base._apply(igor, [(device, row, back)])
        row["back_to"] = row.pop("set", {})
    if left:
        row["left_because_it_was_changed_since"] = left
    return row


def _undo_look(igor, step, device):
    row = {"device": device.get("name")}
    try:
        now = _ask(igor, "GET", f"/api/looks/{device['id']}/{step['look']}").get("doc")
    except Refused:
        return {**row, "problem": "the face or theme is not there any more"}
    if igor_kept.mark(now) != step["after"]:
        return {**row, "left_because_it_was_changed_since": [step["look"]]}
    if step["before"] is not None:
        _ask(igor, "POST", f"/api/looks/{device['id']}", {
            "kind": step["kind"], "id": step["look"], "like": step["look"], "doc": step["before"]})
        return {**row, "done": f"{step['before'].get('name')} is as it was"}
    igor._devices = None            # its settings were put back a moment ago
    device = next((d for d in igor.devices() if d.get("id") == step["device"]), device)
    if step["look"] in [s.get("value") for _g, s in base._settings(device)]:
        return row                  # somebody chose it for something else since
    _ask(igor, "POST", f"/api/looks/{device['id']}", {"id": step["look"], "gone": True})
    return row


def _undo_give(igor, step):
    shown = next((p for p in igor.panels() if step["node"] in (p.get("used") or [])), {})
    device = next((d for d in igor.devices() if base._node(d) == step["node"]), {})
    row = {"device": device.get("name") or step["node"]}
    if (shown.get("id") or "") != step["after"]:
        return {**row, "left_because_it_was_changed_since": ["panel"]}
    was = next((p for p in igor.panels() if p.get("id") == step["before"]), None)
    if step["before"] and was is None:
        return {**row, "problem": "the panel it showed before is gone"}
    if was and igor_kept.mark(was.get("doc")) != step["mark"]:
        return {**row, "problem": f"{was.get('name')} was changed since, so put it there with "
                                  "igor_panel_save if the person wants it"}
    igor.ask("POST", "/api/panels/give", {"node": step["node"], "id": step["before"]})
    return {**row, "shows": was.get("name") if was else "no panel"}


def _undo_panel(srv, igor, step):
    is_ = next((p for p in igor.panels() if p.get("id") == step["panel"]), None)
    if is_ is None:
        return {"problem": "the panel is gone"}
    if base._state(is_) != step["after"]:
        return {"panel": is_.get("name"), "left_because_it_was_changed_since": ["panel"]}
    if step["do"] == "made":
        igor.ask("POST", "/api/panels/remove", {"id": is_["id"]})
        return {"done": f"{is_.get('name')} is gone again."}
    return base._undo(srv, igor, is_)


def _undo_name(igor, step, device):
    if [device.get("name"), device.get("area") or ""] != step["after"]:
        return {"device": device.get("name"), "left_because_it_was_changed_since": ["name or room"]}
    name, area = step["before"]
    igor.ask("POST", f"/api/name/{device['id']}", {"name": name, "room": area}, timeout=40)
    return {"device": name, "done": "it has its name and room back"}


@answered
def igor_undo(srv, device="", panel="", list=False, confirm=False):  # noqa: A002 — the tool's own word
    """The last change brAIn made on Igor, there or anywhere, taken back."""
    igor, device, panel = base.Igor(srv), str(device or "").strip(), str(panel or "").strip()
    rows = igor_kept.changes()
    if device:
        ident = base._one(igor.devices(), device, "device")
        # What a screen shows is a panel's as well.
        shown = base._shown_by(igor, ident) or {}
        rows = [r for r in rows if any(s.get("device") == ident["id"] or (
            s.get("panel") and s["panel"] == shown.get("id")) for s in r["steps"])]
    elif panel:
        ident = base._one(igor.panels(), panel, "panel")
        rows = [r for r in rows if any(ident["id"] in (s.get("panel"), s.get("after"), s.get("before"))
                                       for s in r["steps"])]
    elif srv._is_voice() and not list:
        # "Undo that" in a room is never about what somebody typed.
        rows = [r for r in rows if r.get("channel") == srv._channel()]
    if list:
        return {"changes": [r.get("did") for r in rows]}
    if not rows:
        raise Refused("There is nothing of brAIn's to take back there.")
    row = rows[0]
    devices = {d.get("id"): d for d in igor.devices()}
    here = [devices[s["device"]] for s in row["steps"] if s.get("device") in devices]
    protected = srv._protected_target({"device_id": sorted({d["id"] for d in here})}) if here else None
    if protected:
        raise Refused(srv.PROTECTED_REFUSAL.format(what="igor_undo", why=protected))
    went, sure = [], confirm is True
    # Asked about before the first step, so that a no leaves nothing half done.
    for step in row["steps"]:
        if step["do"] == "set" and devices.get(step["device"], {}).get("is"):
            base._ask_first(srv, [(devices[step["device"]], {}, step["before"])], sure)
    for step in row["steps"][::-1]:
        one = devices.get(step.get("device")) or {}
        try:
            if step["do"] in ("set", "look", "name") and not one.get("is"):
                raise Refused(one.get("problem") or "it does not answer")
            went.append({
                "set": lambda s=step, d=one: _undo_set(srv, igor, s, d, sure),
                "look": lambda s=step, d=one: _undo_look(igor, s, d),
                "name": lambda s=step, d=one: _undo_name(igor, s, d),
                "give": lambda s=step: _undo_give(igor, s),
                "panel": lambda s=step: _undo_panel(srv, igor, s),
                "made": lambda s=step: _undo_panel(srv, igor, s)}[step["do"]]())
        except Refused as no:
            went.append({"device": one.get("name"), "problem": str(no)})
    worked = [w for w in went if "problem" not in w
              and not (len(w) <= 2 and "left_because_it_was_changed_since" in w)]
    if worked or not [w for w in went if "problem" in w]:
        igor_kept.drop(row.get("id"))
    out = {"took_back": row.get("did"), "how": [w for w in went if w]}
    return out if worked else {"error": "Nothing was taken back.", **out}


RUN = {**{name: getattr(base, name) for name in base.TOOL_NAMES},
       "igor_look": igor_look, "igor_look_save": igor_look_save,
       "igor_look_picture": igor_look_picture, "igor_undo": igor_undo}
