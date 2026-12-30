"""Tools for other BRUH apps, kept out of the server's own file: what a model
is told about each one, and for BRUH Cast the call each tool turns into.

Nothing here talks to anything. The server (ha_mcp_server.py) makes every
call, through the checks all of its calls go through.
"""

TWINKLY_STYLES = ("steady", "twinkle", "sparkle", "breathe", "drift", "candle",
                  "snowfall", "glow")
TWINKLY_ARRANGEMENTS = ("mixed", "sequence", "bands")
# A described look has up to this many layers.
TWINKLY_MAX_LAYERS = 6

TWINKLY_TOOLS = [
    # BRUH Twinkly — calm looks for Twinkly lights, through its integration.
    {
        "name": "twinkly_status",
        "description": (
            "BRUH Twinkly's lights (Twinkly trees, strings, curtains): each "
            "set's name, whether it is online and on, its brightness and the "
            "look it is playing; every look there is (name, style, colors, "
            "built_in or the household's own); and what each style does. "
            "Read-only."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "twinkly_control",
        "description": (
            "Drive Twinkly lights through BRUH Twinkly. tree is the lights' "
            "name, left out when there is only one set. action play: put a "
            "look on (look: its name from twinkly_status; part of a name is "
            "enough). A look not stored on the lights yet is written into "
            "their memory first, which takes a few seconds; when the memory "
            "is full and the household has not let BRUH Twinkly manage it, "
            "the answer says so: tell the person, never clear it yourself. "
            "action on / off. action brightness: brightness 0-100. Answers "
            "with a sentence; repeat it."
        ),
        "inputSchema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["play", "on", "off", "brightness"]},
            "tree": {"type": "string"},
            "look": {"type": "string"},
            "brightness": {"type": "number"}},
            "required": ["action"]},
    },
    {
        "name": "twinkly_design",
        "description": (
            "Make, try or change a look for Twinkly lights in BRUH Twinkly, "
            "the same as its Create tab, or delete one of the household's own. "
            "Any effect a person describes is made as layers (below); a "
            "built-in style is the quick way to a simple one. When a person "
            "describes an effect, preview it first (it shows on the lights "
            "within a second, nothing is saved), say what they are seeing, "
            "adjust on what they say, and save it only when they keep it. "
            "action preview: layers (and loop), or a style and its settings, "
            "or look (a saved look's name); hold 10-900 seconds (default "
            "120), tree. action stop_preview: tree. action save: name "
            "(required); look to change one of the household's own looks "
            "instead of making a new one; based_on to start from any look and "
            "change only what you give; play=true puts it on the lights "
            "(tree), written into their memory. "
            "BUILT-IN style: steady, twinkle (bulbs gently dim and return), "
            "sparkle (a few bulbs flash softly), breathe (the whole tree "
            "slowly brightens and dims), drift (bulbs move slowly between the "
            "colors), candle (a warm flicker), snowfall (flakes drift down the "
            "tree), glow (a slow wave rises); colors: 1-8 hex colors, or "
            "kelvin for one white (2200 candle, 2700 warm, 4000 neutral, 6500 "
            "cool); arrange with several colors: mixed, sequence, bands; "
            "speed 1 (very slow) to 10 (lively), keep it low; strength 0-100, "
            "density 0-100, accent (the sparkle's color), seed. "
            "DESCRIBED look (no style): layers, 1-6 objects bottom first, and "
            "loop (seconds, 4-60, default 20; every motion repeats a whole "
            "number of times per loop, so it is seamless). Every colour "
            "layer: type, colors (1-8 hex, required), blend (normal, add, "
            "screen, multiply, lighten), opacity 0-100, region {axis, from, "
            "to} in % (from > to wraps). Axes: height (0 bottom, 1 top), "
            "angle (around the trunk), spiral (height x turns + angle), "
            "radius, index (along the string), none. Positive cycles move "
            "up, around, outward. Types: solid; gradient (axis, turns -8-8, "
            "repeat 1-12, sharpness 0 melts-100 stripes, cycles -30-30); wave "
            "(bands or a chase: axis, turns, repeat 1-40, width 2-100, "
            "sharpness, cycles -30-30: with several colors they go to the next "
            "multiple of the number of colors); noise (flowing colour, aurora: scale 1-10, "
            "flow 0-12, axis + cycles -6-6 drift, contrast, coverage 0-100); "
            "twinkle (density, cycles 1-30); sparkle (glints, fireflies: "
            "density, fade 10-100 tenths of a second). Modifiers dim what is "
            "under them and take no colors: pulse (depth, cycles, axis + "
            "repeat to roll), flicker (depth, cycles 1-20; a calm candle is "
            "about cycles 4 in 20 s). At least one layer paints colour. "
            "Examples: candy-cane spiral [{\"type\":\"gradient\",\"axis\":"
            "\"spiral\",\"turns\":3,\"repeat\":2,\"sharpness\":85,"
            "\"colors\":[\"#E5262B\",\"#FFE4CE\"],\"cycles\":1}]; fireflies "
            "over deep blue [{\"type\":\"solid\",\"colors\":[\"#0B1E4D\"]},"
            "{\"type\":\"sparkle\",\"colors\":[\"#D8F25C\",\"#FFD27A\"],"
            "\"density\":25,\"fade\":30,\"blend\":\"add\"}] with loop 30. "
            "BRUH Twinkly keeps every bulb to at most two brightness turns a "
            "second, so nothing strobes. A look it cannot make is refused "
            "with a sentence naming the field: fix that field and try again; "
            "if it says BRUH Twinkly needs updating, tell the person. "
            "action delete: look. Answers with a sentence; repeat it."
        ),
        "inputSchema": {"type": "object", "properties": {
            "action": {"type": "string",
                       "enum": ["preview", "stop_preview", "save", "delete"]},
            "name": {"type": "string"},
            "look": {"type": "string"},
            "based_on": {"type": "string"},
            "style": {"type": "string", "enum": list(TWINKLY_STYLES)},
            "colors": {"type": "array", "items": {"type": "string"}},
            "kelvin": {"type": "number"},
            "arrange": {"type": "string", "enum": list(TWINKLY_ARRANGEMENTS)},
            "speed": {"type": "number"},
            "strength": {"type": "number"},
            "density": {"type": "number"},
            "accent": {"type": "string"},
            "brightness": {"type": "number"},
            "seed": {"type": "number"},
            "layers": {"type": "array", "maxItems": TWINKLY_MAX_LAYERS,
                       "items": {"type": "object"}},
            "loop": {"type": "number"},
            "hold": {"type": "number"},
            "blurb": {"type": "string"},
            "play": {"type": "boolean"},
            "tree": {"type": "string"}},
            "required": ["action"]},
    },
]

CAST_TOOLS = [
    # BRUH Cast — Home Assistant's dashboards on any screen.
    {
        "name": "cast_status",
        "description": (
            "BRUH Cast's screens (Echo Shows running TECHO5, tablets, phones, "
            "TVs): each one's name, whether it is connected, the page it shows "
            "now, the page it always goes back to (home) and its settings; the "
            "browsers waiting to be let in (their codes are only on their own "
            "screens, so ask the person to read theirs out); the TECHO5 "
            "devices that can be connected; the dashboards and views, and the "
            "web pages, a screen can show; and the addresses to open. "
            "Read-only."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "cast_show",
        "description": (
            "Drive a screen through BRUH Cast. screen is its name from "
            "cast_status. action show: put a page on it (target: a dashboard, "
            "a view as \"Dashboard / View\", a web page's name or a path such "
            "as /lovelace/cameras); it stays until something else is shown, or "
            "goes back by itself after seconds. A screen that shows a dashboard "
            "for a moment (a camera when the doorbell rings) wants seconds. "
            "action home: back to its own page. action reload: load the page "
            "again. action hide: close the dashboard on an Echo Show, which "
            "goes back to its own clock. To change the page it always shows, "
            "use cast_setup. Answers with a sentence; repeat it."
        ),
        "inputSchema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["show", "home", "reload", "hide"]},
            "screen": {"type": "string"},
            "target": {"type": "string"},
            "seconds": {"type": "integer"}},
            "required": ["action", "screen"]},
    },
    {
        "name": "cast_look",
        "description": (
            "What a BRUH Cast screen shows right now, as a picture. Use it to "
            "check a dashboard you changed the way the household sees it, or "
            "when somebody says a screen looks wrong. Only when a person asked."
        ),
        "inputSchema": {"type": "object", "properties": {
            "screen": {"type": "string"}}, "required": ["screen"]},
    },
    {
        "name": "cast_setup",
        "description": (
            "Set up BRUH Cast. action connect: point a TECHO5 device Home "
            "Assistant already has at BRUH Cast (device: its name from "
            "cast_status); nothing is typed on the device. action approve: let "
            "in a browser that shows a six-digit code (code, as the person "
            "reads it from that screen; name for the screen; target for its "
            "dashboard); a screen that is let in sees and uses the "
            "dashboards. action "
            "settings: screen, and any of name, home (the page it always "
            "shows), kiosk (hide the header), zoom 0.5-3, theme dark or light, "
            "return_minutes (go back to home after nobody has touched it that "
            "long; 0 never). action remove: forget a screen. action add_page: "
            "a web page that is not Home Assistant's (name, url, refresh in "
            "seconds, 0 never). action remove_page: name. Answers with a "
            "sentence; repeat it."
        ),
        "inputSchema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": [
                "connect", "approve", "settings", "remove", "add_page", "remove_page"]},
            "device": {"type": "string"},
            "code": {"type": "string"},
            "screen": {"type": "string"},
            "name": {"type": "string"},
            "target": {"type": "string"},
            "home": {"type": "string"},
            "kiosk": {"type": "boolean"},
            "zoom": {"type": "number"},
            "theme": {"type": "string", "enum": ["dark", "light"]},
            "return_minutes": {"type": "integer"},
            "url": {"type": "string"},
            "refresh": {"type": "integer"}},
            "required": ["action"]},
    },
    {
        "name": "cast_layout",
        "description": (
            "What a room's controls look like on its screens (BRUH Cast's room "
            "controls, which an Echo Show draws itself): where each slider, "
            "dial, blind and key is, its size, colors, text and icons, several "
            "pages, and new controls made from shapes that are tapped, dragged "
            "or turned. Use it for \"make the fan dial bigger\", \"add a page "
            "for the TV\", \"start over with something minimal\". Start with "
            "action get: it answers with the layout as text, how one is "
            "written (guide), what the room may use, and a picture. Then "
            "action try with the whole new text draws it and saves nothing; "
            "look at the picture and fix what overlaps or is cut off. action "
            "save with text puts it on the room's screens. action change "
            "replaces old with new, for a small edit. action undo takes the "
            "last change back. action standard goes back to the layout Cast "
            "makes by itself. room is the room's name; page picks the page in "
            "the picture; look (day, evening, night) its colors. It changes "
            "how things look and not what the screen may do: a lock, a switch "
            "or another room's things have to be allowed by a person in Cast, "
            "under Edit room."
        ),
        "inputSchema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": [
                "get", "try", "save", "change", "undo", "standard"]},
            "room": {"type": "string"},
            "text": {"type": "string"},
            "old": {"type": "string"},
            "new": {"type": "string"},
            "page": {"type": "integer"},
            "look": {"type": "string", "enum": ["day", "evening", "night"]}},
            "required": ["action"]},
    },
]

# Each action of cast_setup: its service, what it must be given and what it may.
CAST_SETUP = {
    "connect": ("connect_device", ("device",), ()),
    "approve": ("approve_screen", ("code",), ("name", "target")),
    "settings": ("set_screen", ("screen",),
                 ("name", "home", "kiosk", "zoom", "theme", "return_minutes")),
    "remove": ("remove_screen", ("screen",), ()),
    "add_page": ("set_page", ("name", "url"), ("refresh",)),
    "remove_page": ("remove_page", ("name",), ()),
}


def cast_show_call(action, screen, target="", seconds=None):
    """(service, data, why not) for one cast_show."""
    service = {"show": "show", "home": "go_home", "reload": "reload",
               "hide": "hide"}.get(str(action or "").strip().lower())
    data = {"screen": str(screen or "").strip()[:80]}
    if not service:
        return "", {}, "Use show, home, reload or hide."
    if not data["screen"]:
        return "", {}, "Name the screen (cast_status lists them)."
    if service == "show":
        data["target"] = str(target or "").strip()[:200]
        if not data["target"]:
            return "", {}, "Say what to show (cast_status lists the pages)."
        if seconds:
            data["seconds"] = seconds
    return service, data, ""


def cast_setup_call(action, given):
    """(service, data, why not) for one cast_setup."""
    known = CAST_SETUP.get(str(action or "").strip().lower())
    if not known:
        return "", {}, "Use " + ", ".join(CAST_SETUP) + "."
    service, needed, others = known
    missing = [key for key in needed if not str(given.get(key) or "").strip()]
    if missing:
        return "", {}, f"{action} needs {' and '.join(missing)}."
    data = {key: given[key] for key in (*needed, *others) if given.get(key) is not None}
    if service == "set_screen" and len(data) == 1:
        return "", {}, "Say what to change: " + ", ".join(others) + "."
    return service, data, ""


def cast_layout_call(action, given):
    """(service, data, why not) for one cast_layout."""
    action = str(action or "").strip().lower()
    needs = {"get": (), "try": ("text",), "save": ("text",), "change": ("old",),
             "undo": (), "standard": ()}.get(action)
    if needs is None:
        return "", {}, "Use get, try, save, change, undo or standard."
    if any(not str(given.get(key) or "").strip() for key in needs):
        return "", {}, f"{action} needs {needs[0]}."
    takes = ("room", "page", "look", *(("old", "new") if action == "change" else needs))
    return "room_layout", {"do": action, **{
        key: given[key] for key in takes if given.get(key) not in (None, "")}}, ""


def cast_layout_answer(result):
    """A layout's answer, with its picture as one."""
    picture = result.pop("picture", "")
    return {"_mcp_image": {"data": picture, "mimeType": "image/png"}, **result} if picture else result


BOXES_FIELDS = ("text", "notes", "label", "area", "person", "date", "hours", "cost",
                "hours_spent", "cost_spent", "progress", "active", "steps",
                "repeat_every", "repeat_unit", "repeat_from")
BOXES_ACTIONS = {
    "add": ("add_box", BOXES_FIELDS),
    "update": ("update_box", BOXES_FIELDS),
    "finish": ("complete_box", ()),
    "reopen": ("reopen_box", ()),
    "step": ("check_step", ("step", "done")),
    "delete": ("delete_box", ()),
    "undo": ("undo", ()),
}

BOXES_TOOLS = [
    # Boxes: the household's projects and to-dos, through its integration.
    {
        "name": "boxes_status",
        "description": (
            "Read Boxes, the household's list of projects and to-dos. Each box "
            "has a name, label, room (area), person it is for, due date, planned hours and cost, "
            "progress, steps and notes; active means under way. Answers with "
            "the boxes and the count, hours and cost of all that match, so "
            "\"how much is left to spend on the yard\" is one call. status: "
            "open (the default), active, overdue, done or all. query: words "
            "the box must hold. after and before are days (YYYY-MM-DD), by due "
            "date, or by finish date for done boxes. Read-only."
        ),
        "inputSchema": {"type": "object", "properties": {
            "status": {"type": "string",
                       "enum": ["open", "active", "overdue", "done", "all"]},
            "query": {"type": "string"},
            "label": {"type": "string"},
            "area": {"type": "string"},
            "person": {"type": "string"},
            "after": {"type": "string"},
            "before": {"type": "string"},
            "limit": {"type": "integer"}}},
    },
    {
        "name": "boxes_edit",
        "description": (
            "Change Boxes when a person asks. action add: text is what there "
            "is to do, plus any field below. update: box, and only the fields "
            "that change. finish, reopen, delete: box. step: box, step (its "
            "words) and done. undo: takes back the newest change, whoever made "
            "it. box is its name, part of its name, or its id; when several "
            "match the answer names them: ask which. date is the due day "
            "(YYYY-MM-DD), empty to take it off. hours and cost are the plan, "
            "hours_spent and cost_spent what it really took. progress 0-100: "
            "above 0 makes a box active and 100 finishes it. label must be one "
            "the household has (the refusal lists them). steps is the whole "
            "list, in order. repeat_every with repeat_unit repeats it (never "
            "stops that), repeat_from due or done. Answers with a sentence: "
            "repeat it."
        ),
        "inputSchema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": list(BOXES_ACTIONS)},
            "box": {"type": "string"},
            "text": {"type": "string"},
            "notes": {"type": "string"},
            "label": {"type": "string"},
            "area": {"type": "string"},
            "person": {"type": "string"},
            "date": {"type": "string"},
            "hours": {"type": "number"},
            "cost": {"type": "number"},
            "hours_spent": {"type": "number"},
            "cost_spent": {"type": "number"},
            "progress": {"type": "integer"},
            "active": {"type": "boolean"},
            "steps": {"type": "array", "items": {"type": "string"}},
            "step": {"type": "string"},
            "done": {"type": "boolean"},
            "repeat_every": {"type": "integer"},
            "repeat_unit": {"type": "string",
                            "enum": ["never", "day", "week", "month", "year"]},
            "repeat_from": {"type": "string", "enum": ["due", "done"]}},
            "required": ["action"]},
    },
]

# BRUH Photos: shared albums copied into the media folder.
PHOTOS_ACTIONS = {
    "add": ("add_album", ("link",)),
    "change": ("change_album", ("album",)),
    "sync": ("sync_album", ()),
    "stop": ("stop_sync", ("album",)),
    "remove": ("remove_album", ("album",)),
}
PHOTOS_SETTINGS = ("name", "folder", "size", "newest", "videos", "sync", "when_removed")
# An album's name and folder are whoever shared it's words.
PHOTOS_TEXT_KEYS = ("name", "folder", "message", "problem")

PHOTOS_TOOLS = [
    {
        "name": "photos_status",
        "description": (
            "BRUH Photos' albums: shared albums from Google Photos and iCloud "
            "copied into Home Assistant's media folder. Each one's name, how "
            "many photos and videos are saved, the folder, whether it is "
            "syncing, the last and next sync, the problem if there is one, and "
            "its settings. An album's link is never included. Read-only."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "photos_edit",
        "description": (
            "Change BRUH Photos when a person asks. action add: link is the "
            "album's shared link as the person gave it, plus any setting "
            "below; never add a link nobody gave you. change: album, and only "
            "the settings that change. sync: album, or every album when it is "
            "left out. stop: stops a sync that is running. remove: takes the "
            "album off the list; photos keep (the default) leaves the files, "
            "remove deletes them after 30 days, so only when the person says "
            "to. album is its name, part of it, or its id; when several match "
            "the answer names them: ask which. Settings: name, folder (inside "
            "media), size (original, large up to 3840 pixels, medium up to "
            "1920), newest (0 is all of them), videos, sync, when_removed "
            "(what happens here to a photo that leaves the album). Answers "
            "with a sentence: repeat it."
        ),
        "inputSchema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": list(PHOTOS_ACTIONS)},
            "album": {"type": "string"},
            "link": {"type": "string"},
            "name": {"type": "string"},
            "folder": {"type": "string"},
            "size": {"type": "string", "enum": ["original", "large", "medium"]},
            "newest": {"type": "integer", "enum": [0, 50, 100, 250, 500, 1000]},
            "videos": {"type": "boolean"},
            "sync": {"type": "string",
                     "enum": ["hourly", "every_6_hours", "daily", "when_asked"]},
            "when_removed": {"type": "string", "enum": ["remove", "keep"]},
            "photos": {"type": "string", "enum": ["keep", "remove"]}},
            "required": ["action"]},
    },
]


def photos_edit_call(action, given):
    """(service, data, why not) for one photos_edit."""
    action = str(action or "").strip().lower()
    if action not in PHOTOS_ACTIONS:
        return "", {}, "action is one of " + ", ".join(PHOTOS_ACTIONS) + "."
    service, needs = PHOTOS_ACTIONS[action]
    data = {k: v for k, v in given.items() if v not in (None, "")}
    for key in needs:
        if not data.get(key):
            return "", {}, ("Which album? photos_status lists them." if key == "album"
                            else "It needs the album's shared link.")
    takes = {*needs, *{"add": PHOTOS_SETTINGS, "change": PHOTOS_SETTINGS,
                       "sync": ("album",), "remove": ("photos",)}.get(action, ())}
    stray = sorted(set(data) - takes)
    if stray:
        return "", {}, f"{action} does not take {', '.join(stray)}."
    if action == "change" and len(data) == 1:
        return "", {}, "Say what to change."
    return service, data, ""
