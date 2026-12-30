"""Which screens brAIn photographs besides its own, and how each is reached.

`screens.py` photographs brAIn's panel. The other BRUH add-ons have panels
too, and Lovelace cards, and Morph draws a whole dashboard, and none of
them could be seen by anything that files issues: a BRUH Garden table off the
edge of a phone was a thing the owner had to notice, screenshot and carry
to Claude Code by hand. This module is the catalog of those screens and
the arithmetic that turns the Supervisor's answer about an add-on into a
URL a browser on this box can open. It decides nothing and fetches nothing
itself (`locate` takes the Supervisor reader as an argument), so it is
driven in tests without a Supervisor.

**An add-on's panel is reached over the hassio network, never ingress.**
Minting an ingress session needs a Home Assistant administrator's token on
a current Supervisor (`esphome.py` says why), and every BRUH panel answers
the hassio bridge (172.30.32.0/23), because that is where the Supervisor's
ingress proxy reaches it from — BRight's and BRUH Minecraft's `_lan_gate`
allow exactly that network — so this container can open the panel the way
the proxy does, at the add-on's own address and ingress
port (the host's gateway for an add-on on the host network). BRUH Garden was
built to live under its ingress path and its gateway passes a request that
already carries it, so it is opened under that path. BRUH Browser trusts
no network (every add-on shares it), so its page is read with the token it
hands brAIn (`token_file`): `screens.py` adds it to the requests the page
makes of its own address, and its panel lets that token read the page but
never its live screen or its saved sign-ins, and change nothing.

**Nothing photographed here can change anything.** A sibling's panel is
somebody's printer, light show or Minecraft world, and the capture presses
tabs. So every target here is captured with the browser's write guard on
(`screens.py`): any request that is not a GET or HEAD is failed before it
leaves the browser, unless its path is one this catalog names as a read
(BRUH Print draws its previews with a POST), and WebSockets are blocked
outright. A panel that misdraws because a write was refused is a truer
picture of "what this screen looks like" than a panel that printed a label.

**The cards and Morph are drawn in a brAIn page** (`/devloop/harness/…`,
loopback only) for the development loop, because what it files leaves the
house and a page of the house's own dashboards should not.

**Home Assistant's own dashboards are photographed in Home Assistant**
(`ha_targets`), for the chat's screenshot tool only: the integration hands
a short-lived token for brAIn's own system user (`morph/eyes`,
custom_components/brain/morph/eyes.py), the page is signed in by putting it
in the frontend's token store before any of HA's script runs, and the
socket guard drops every message that would change anything
(`screens._HA_SOCKET_GUARD_JS`). The page hands them a `hass` whose states
and reads are the house's own, through a read-only proxy, and whose
`callService` refuses: what is photographed is the card on this house's
data, and pressing nothing in it can reach the house.
"""
from __future__ import annotations

import json
import os
import re

from textclip import said

from . import siblings

# BRUH Browser's token for brAIn, which its panel lets read its page.
BROWSER_TOKEN_FILE = os.environ.get("BRAIN_BROWSER_TOKEN_FILE",
                                    "/config/.bruh_browser/api_token")

# The host, seen from this container, for an add-on on the host network.
HOST_GATEWAY = os.environ.get("BRAIN_HOST_GATEWAY", "172.30.32.1")

# A screen is (slug, label, how). `how` is ("click", css selector) — the
# tab's own button, pressed the way a person presses it — or ("path",
# "/crops"), a route opened by URL. Slugs are short: they become file
# names together with the add-on's key.
PANELS: dict[str, dict] = {
    "bruh-garden": {
        "prefix": True,
        "screens": [
            ("today", "Today", ("path", "/")),
            ("crops", "Crops", ("path", "/crops")),
            ("garden", "Garden", ("path", "/garden")),
            ("weather", "Weather", ("path", "/weather")),
            ("products", "Products", ("path", "/products")),
            ("inventory", "Inventory", ("path", "/inventory")),
            ("harvest", "Harvest", ("path", "/harvest")),
            ("tank", "Tank", ("path", "/tank")),
        ],
        # BRUH Garden's screens read through POST /api/db (its client half of
        # the supabase-js subset), which also carries its writes — so only
        # a body whose action is a select is let through.
        "reads": [{"path": r"/api/db$", "field": "action", "equals": "select"}],
    },
    "bruh-bambu-studio": {
        "screens": [
            ("printers", "Printers", ("click", '.tab[data-view="printers"]')),
            ("files", "Files", ("click", '.tab[data-view="files"]')),
            ("studio", "Studio", ("click", '.tab[data-view="studio"]')),
        ],
    },
    "bruh-print": {
        "screens": [
            ("quick", "Quick", ("click", '.tab[data-view="quick"]')),
            ("design", "Design", ("click", '.tab[data-view="design"]')),
            ("templates", "Templates", ("click", '.tab[data-view="templates"]')),
            ("printer", "Printer", ("click", '.tab[data-view="printer"]')),
            ("history", "History", ("click", '.tab[data-view="history"]')),
        ],
        # The preview is drawn by a POST that renders and returns a PNG.
        "reads": [{"path": r"/api/preview$"},
                  {"path": r"/api/template/[^/]+/preview$"}],
    },
    "bright": {
        "screens": [
            ("lab", "Lab", ("click", '.tab[data-tab="lab"]')),
            ("map", "Light Map", ("click", '.tab[data-tab="map"]')),
            ("effects", "Effects", ("click", '.tab[data-tab="effects"]')),
            ("library", "Library", ("click", '.tab[data-tab="library"]')),
            ("shows", "Shows", ("click", '.tab[data-tab="shows"]')),
            ("party", "Party", ("click", '.tab[data-tab="party"]')),
        ],
    },
    "bruh_minecraft_server": {
        "screens": [
            ("dashboard", "Dashboard", ("click", '.tab[data-tab="dashboard"]')),
            ("players", "Players", ("click", '.tab[data-tab="players"]')),
            ("properties", "Server Properties", ("click", '.tab[data-tab="properties"]')),
            ("addons", "Add-ons", ("click", '.tab[data-tab="addons"]')),
            ("backups", "Backups", ("click", '.tab[data-tab="backups"]')),
            ("worlds", "Worlds", ("click", '.tab[data-tab="worlds"]')),
        ],
    },
    # Its page answers a GET from the hassio network; every write only the
    # ingress proxy (bruh-twinkly/panel/server.py's `guard`).
    "bruh-twinkly": {
        "screens": [
            ("looks", "Looks", ("click", '.tab[data-tab="looks"]')),
            ("create", "Create", ("click", '.tab[data-tab="create"]')),
            ("lights", "My lights", ("click", '.tab[data-tab="lights"]')),
        ],
    },
    # One page. A read from the hassio network never carries a picture of a
    # screen, the key or a code (bruh-cast/panel/server.py's `guard`), so the
    # cards say what a screen shows and draw no picture of it.
    "bruh-cast": {
        "screens": [
            ("screens", "Screens", ("path", "/")),
            ("add", "Add a screen", ("click", "#addBtn")),
        ],
    },
    # The shelf answers any reader, and its `#/look/…` routes open a book of
    # each kind without knowing which books a house has (bruh-books/panel/
    # app.js `route`): the first by title, opened to a page inside it, or
    # its opening screen with `/cover`. A look saves no reading position.
    "bruh-books": {
        "min_version": "0.1.7",
        "refused": "BRUH Books 0.1.7 or later has the pages brAIn photographs",
        "screens": [
            ("kids", "The kids' shelf", ("path", "/#/")),
            ("shelf", "Every shelf", ("path", "/#/look/shelf")),
            ("add", "Add books", ("path", "/#/look/manage")),
            ("cover", "A book's opening screen", ("path", "/#/look/pages/cover")),
            ("pages", "A picture book", ("path", "/#/look/pages")),
            ("video", "A video book", ("path", "/#/look/video")),
            ("novel", "A novel", ("path", "/#/look/novel")),
        ],
    },
    # Boxes has no entry on purpose: its page is the household's own plans and
    # what they cost, and it answers only the ingress proxy
    # (boxes/panel/server.py `guard`). Its cards are drawn on made-up boxes
    # (`harness._examples`). BRUH Photos has none either: its page is the
    # family's own pictures.
    # One page with no tabs (bruh-browser/panel/index.html): the errands,
    # and what Setup and How this works open. The live screen draws
    # nothing here, because its socket is held back like every other.
    "bruh-browser": {
        "token_file": BROWSER_TOKEN_FILE,
        # Its token reads the page from this release on; an older one
        # answers 403, which is a reason, never a picture of an error.
        "min_version": "0.4.4",
        "refused": "BRUH Browser 0.4.4 or later lets brAIn photograph its page",
        "screens": [
            ("errands", "Errands", ("path", "/")),
            ("setup", "Setup", ("click", "#setupToggle")),
            ("how", "How this works", ("click", "#howCard > summary")),
        ],
    },
}

# What is drawn in brAIn's harness page: (product key, slug, label, the
# harness's name for it). Morph has no panel of its own to open — it is
# brAIn's Home tab, drawn by Home Assistant — so the harness is how it is
# seen at all.
HARNESS: list[tuple[str, str, str, str]] = [
    ("morph", "dashboard", "Dashboard", "morph"),
    ("bruh-print", "card", "Lovelace card", "print-card"),
    ("bruh-bambu-studio", "card", "Lovelace card", "bambu-card"),
    ("bruh-garden", "cards", "Lovelace cards", "bruh-garden-cards"),
    ("boxes", "cards", "Example Lovelace cards", "boxes-cards"),
]

# The harness's card files, as (name → the paths it may be read from, in
# order). A name off the URL is looked up here and nowhere else.
CARD_FILES: dict[str, tuple[str, ...]] = {
    "bruh-print-card.js": ("/config/www/bruh_print/bruh-print-card.js",),
    "bruh-bambu-card.js": ("/config/www/bruh_bambu/bruh-bambu-card.js",
                           "/config/morph/cards/bruh-bambu-printer.js"),
    "bruh-garden-cards.js": ("/config/custom_components/bruh_garden/frontend/bruh-garden-cards.js",
                          "/config/morph/cards/bruh-garden.js"),
    "boxes-cards.js": ("/config/custom_components/boxes/frontend/boxes-cards.js",
                       "/config/morph/cards/boxes.js"),
}
MORPH_FRONTEND = os.environ.get("BRAIN_MORPH_FRONTEND",
                                "/config/custom_components/brain/morph/frontend")
MORPH_CARDS = os.environ.get("BRAIN_MORPH_CARDS", "/config/morph/cards")
# The house's own copies of Morph's modules, and the service's word on
# which of them are in use (`morphcode.py`): the Home tab runs a copy in
# use instead of Morph's own (`static.pick`), so the harness does too.
MORPH_CODE_DIR = os.environ.get("BRAIN_MORPH_CODE_DIR", "/config/morph/frontend")
MORPH_CODE_STATE = os.environ.get("BRAIN_MORPH_CODE_STATE", "/config/.morph/code.json")
MODULE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,60}\.js$")

# The Home Assistant WebSocket commands the harness may ask, all of which
# only read. Everything else is refused in the proxy, whatever the page
# asks: a card that tries to write meets the same answer a button would.
READ_COMMANDS = frozenset({
    "get_states", "get_config", "morph/load", "morph/tell_status",
    "history/history_during_period", "recorder/statistics_during_period",
    "logbook/get_events",
    "config/entity_registry/list_for_display", "config/device_registry/list",
    "config/area_registry/list",
})
# What is passed on of each registry's answer (`passed_on`), under the names
# Core gives the fields: what the page hands a card (`harness.registries`).
# Nothing a person types into a registry is among them (a name, an alias, a
# picture, an address, a serial number), because a picture is cleaned of the
# names the states carry and those are others.
DEVICE_FIELDS = ("id", "area_id", "via_device_id", "entry_type",
                 "manufacturer", "model", "disabled_by")
ENTITY_FIELDS = ("ei", "di", "ai", "pl", "tk", "ic", "hb", "ec", "dp")
AREA_FIELDS = ("area_id", "name", "icon")
# A label's id is spelled from the name somebody gave it: only the one a card
# reads (what is meant to stay on) is passed on.
READ_LABELS = frozenset({"always_on"})
# A service whose answer is data and which changes nothing (a weather
# card's forecast, whichever way the card asks: `harness.forecasts`).
READ_SERVICES = frozenset({("weather", "get_forecasts")})


def key_for(product: str) -> str:
    """The catalog key of a product name, or "" for brAIn and strangers."""
    spec = siblings.spec_by_name(product)
    return spec["key"] if spec else ""


def file_key(key: str) -> str:
    """A catalog key as it may appear in a picture's file name."""
    return re.sub(r"[^a-z0-9-]", "-", str(key or "").lower())


# Morph is part of brAIn since 4.0, so it is no add-on of the catalog's: it
# is drawn while its switch (⚙ › Features) is on, at brAIn's own version.
MORPH_PRODUCT = "Morph"


def morph_on() -> bool:
    try:
        import features  # noqa: PLC0415 — panel-local
        return features.on("morph")
    except Exception:  # noqa: BLE001 — an unreadable switch draws nothing
        return False


def product_for(key: str) -> str:
    if key == "morph":
        return MORPH_PRODUCT
    for s in siblings.CATALOG:
        if s["key"] == key:
            return s["name"]
    return ""


def panel_url(info: dict, prefix: bool = False) -> str:
    """The URL this container opens an add-on's panel at, or "" when the
    Supervisor's answer does not say where it is (no ingress, no port)."""
    if not isinstance(info, dict) or not info.get("ingress"):
        return ""
    try:
        port = int(info.get("ingress_port") or 0)
    except (TypeError, ValueError):
        return ""
    if not 0 < port < 65536:
        return ""
    host = HOST_GATEWAY if info.get("host_network") else str(info.get("ip_address") or "")
    if not re.fullmatch(r"[0-9a-fA-F.:]{3,45}|[a-z0-9][a-z0-9.-]{0,62}", host or ""):
        return ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    base = f"http://{host}:{port}"
    if prefix:
        entry = str(info.get("ingress_entry") or "")
        if not re.fullmatch(r"/api/hassio_ingress/[A-Za-z0-9_-]{8,128}", entry.rstrip("/")):
            return ""
        base += entry.rstrip("/")
    return base + "/"


def screen_script(how) -> str:
    """The page script that shows a click-screen, or "" for a path screen.
    It raises in the page when the button is not there, which is a
    screen that could not be opened rather than a picture of the wrong
    tab."""
    if not how or how[0] != "click":
        return ""
    sel = str(how[1]).replace("\\", "\\\\").replace("'", "\\'")
    return (f"(() => {{ const b = document.querySelector('{sel}'); "
            f"if (!b) throw new Error('no such tab'); b.click(); "
            f"return new Promise((r) => setTimeout(r, 400)); }})()")


def locate(get) -> dict:
    """Every installed BRUH add-on's panel, as targets ``screens.capture``
    takes, plus the products this pass could not reach.

    ``get`` is the Supervisor reader (`siblings._get`'s shape). Answers
    ``{"targets": [...], "versions": {product: version}, "unreached":
    {product: why}}``. Never raises: a Supervisor that will not answer is
    a sentence, and every catalog add-on is then unreached."""
    out = {"targets": [], "versions": {}, "unreached": {}}
    if morph_on():
        out["versions"][MORPH_PRODUCT] = os.environ.get("ADDON_VERSION", "dev")[:40]
    try:
        listing = get("/addons")
    except Exception as exc:  # noqa: BLE001 — one sentence for all of them
        for s in siblings.CATALOG:
            out["unreached"][s["name"]] = f"could not list the add-ons: {said(exc)}"[:160]
        return out
    rows = (listing or {}).get("addons") if isinstance(listing, dict) else listing
    seen: dict[str, str] = {}
    for row in rows or []:
        if isinstance(row, dict):
            spec = siblings.spec_for(row.get("slug"), row.get("name"))
            if spec and spec["key"] not in seen:
                seen[spec["key"]] = str(row["slug"])
    for spec in siblings.CATALOG:
        key, name = spec["key"], spec["name"]
        if key not in seen:
            out["unreached"][name] = "not installed"
            continue
        try:
            info = get(f"/addons/{seen[key]}/info")
        except Exception as exc:  # noqa: BLE001
            out["unreached"][name] = f"could not read its info: {said(exc)}"[:160]
            continue
        if not isinstance(info, dict):
            out["unreached"][name] = "its info could not be read"
            continue
        out["versions"][name] = str(info.get("version") or "?")[:40]
        panel = PANELS.get(key)
        if not panel:         # its cards may still be drawn in the harness
            if not any(row[0] == key for row in HARNESS):
                out["unreached"][name] = "it has no screens to photograph"
            continue
        if info.get("state") != "started":
            out["unreached"][name] = f"it is {info.get('state') or 'not running'}"
            continue
        url = panel_url(info, prefix=bool(panel.get("prefix")))
        if not url:
            out["unreached"][name] = "the Supervisor did not say where its panel is"
            continue
        if panel.get("min_version") and older(info.get("version"), panel["min_version"]):
            out["unreached"][name] = str(panel.get("refused") or "it is too old")
            continue
        if panel.get("token_file") and not auth_header(panel["token_file"]):
            out["unreached"][name] = "it has not written its token for brAIn yet"
            continue
        out["targets"].append(target(key, name, url))
    return out


def target(key: str, product: str, url: str) -> dict:
    """One add-on's panel as a capture target."""
    panel = PANELS[key]
    fkey = file_key(key)
    screens = []
    base = url.rstrip("/")
    for slug, label, how in panel["screens"]:
        if how[0] == "path":
            screens.append({"slug": f"{fkey}-{slug}", "label": f"{product} › {label}",
                            "url": base + how[1], "script": ""})
        else:
            screens.append({"slug": f"{fkey}-{slug}", "label": f"{product} › {label}",
                            "url": url, "script": screen_script(how)})
    return {"key": key, "product": product, "url": url, "guard": True,
            "reads": list(panel.get("reads") or []), "screens": screens,
            **({"token_file": panel["token_file"],
                "refused": str(panel.get("refused") or "")}
               if panel.get("token_file") else {})}


def older(version, than: str) -> bool:
    """Whether an add-on's version is under ``than``; a version that cannot
    be read is not called older (the page's own answer then decides)."""
    def parts(v):
        nums = re.findall(r"\d+", str(v or ""))[:3]
        return tuple(int(n) for n in nums) if nums else None
    have, want = parts(version), parts(than)
    return bool(have and want and have < want)


def auth_header(path: str) -> str:
    """``Bearer <token>`` from an add-on's token file, or "" when it cannot
    be read or is too short to be one."""
    try:
        with open(path, encoding="utf-8") as f:
            token = f.read(512).strip()
    except (OSError, UnicodeDecodeError):
        return ""
    return f"Bearer {token}" if len(token) >= 32 and token.isprintable() and " " not in token else ""


def harness_targets(panel_base: str, products: dict[str, str]) -> list[dict]:
    """The cards and Morph, drawn in brAIn's own harness page. Only an
    installed add-on's card is drawn (``products`` is name → version)."""
    out = []
    base = panel_base.rstrip("/")
    for key, slug, label, name in HARNESS:
        product = product_for(key)
        if product not in products:
            continue
        out.append({"key": key, "product": product, "url": f"{base}/devloop/harness/{name}",
                    "guard": True, "reads": [],
                    "screens": [{"slug": f"{file_key(key)}-{slug}", "label": f"{product} › {label}",
                                 "url": f"{base}/devloop/harness/{name}", "script":
                                 "window.__harnessReady || Promise.resolve()"}]})
    return out


# Home Assistant as this container reaches it (the Supervisor's network).
HA_HOST = os.environ.get("BRAIN_HA_HOST", "homeassistant")
HA_PRODUCT = "Home Assistant"
# How long a dashboard is given to draw once its page has loaded: the
# frontend is a single page that builds the view after its socket answers.
HA_READY_JS = r"""
(async () => {
  const deep = (root, name) => {
    const q = [root];
    for (let n = 0; q.length && n < 6000; n++) {
      const x = q.shift(); if (!x) continue;
      if (x.localName === name) return x;
      if (x.shadowRoot) q.push(x.shadowRoot);
      for (const c of (x.children || [])) q.push(c);
    }
    return null;
  };
  for (let i = 0; i < 150; i++) {
    const root = document.querySelector("home-assistant");
    const view = root && deep(root, "hui-view");
    if (view && (view.shadowRoot || view.children.length)) break;
    await new Promise((r) => setTimeout(r, 100));
  }
  await new Promise((r) => setTimeout(r, 2000));
})()
"""


def ha_base(eyes: dict) -> str:
    """Home Assistant's address from inside this container."""
    try:
        port = int((eyes or {}).get("port") or 8123)
    except (TypeError, ValueError):
        port = 8123
    if not 0 < port < 65536:
        port = 8123
    host = HA_HOST if re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,62}|[0-9.]{7,15}", HA_HOST) else "homeassistant"
    return f"{'https' if (eyes or {}).get('ssl') else 'http'}://{host}:{port}"


def ha_init(base: str, token: str, expires_in: int = 1800) -> str:
    """The script that signs a page in: Home Assistant's frontend reads its
    tokens from localStorage "hassTokens", for its own origin only."""
    data = {"hassUrl": base, "clientId": base + "/", "access_token": str(token or ""),
            "token_type": "Bearer", "expires_in": int(expires_in or 1800), "refresh_token": ""}
    return ("(() => { try { if (location.origin !== %s) return; const d = %s; "
            "d.expires = Date.now() + Math.max(60, d.expires_in - 120) * 1000; "
            "localStorage.setItem('hassTokens', JSON.stringify(d)); } catch (e) {} })();"
            % (json.dumps(base), json.dumps(data)))


def _ha_slug(key: str, path: str, used: set) -> str:
    base = "ha-" + file_key(key)[:28].strip("-") + "-" + file_key(path)[:20].strip("-")
    base = re.sub(r"-{2,}", "-", base).strip("-")[:54] or "ha"
    cand, n = base, 2
    while cand in used:
        cand, n = f"{base}-{n}", n + 1
    used.add(cand)
    return cand


def ha_targets(eyes: dict) -> list[dict]:
    """Every Home Assistant dashboard's tabs as one capture target, signed
    in with ``eyes``'s token; [] without one."""
    if not isinstance(eyes, dict) or not eyes.get("access_token"):
        return []
    base = ha_base(eyes)
    used: set = set()
    screens = []
    for d in eyes.get("dashboards") or []:
        if not isinstance(d, dict):
            continue
        url_path = str(d.get("url_path") or "lovelace")
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", url_path):
            continue
        for v in d.get("views") or []:
            path = str((v or {}).get("path") or (v or {}).get("index") or 0)
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", path):
                path = str(int((v or {}).get("index") or 0))
            screens.append({
                "slug": _ha_slug(d.get("key") or url_path, path, used),
                "label": f"{HA_PRODUCT} › {d.get('title') or url_path} › {(v or {}).get('title') or path}",
                "url": f"{base}/{url_path}/{path}", "script": HA_READY_JS,
                "dashboard": url_path, "view": path})
    if not screens:
        return []
    return [{"key": "home-assistant", "product": HA_PRODUCT, "url": base + "/", "guard": True,
             "reads": [], "sockets": True, "init": ha_init(base, eyes["access_token"], eyes.get("expires_in") or 1800),
             "screens": screens}]


def card_file(name: str) -> str:
    """The path a harness card file is read from, or "" when there is none
    on this box (the add-on is not installed, or never copied it)."""
    for path in CARD_FILES.get(str(name or ""), ()):
        if os.path.isfile(path):
            return path
    return ""


def module_file(root: str, name: str) -> str:
    """A Morph module or card file by name under ``root``, or ""."""
    if not MODULE_RE.match(str(name or "")):
        return ""
    base = os.path.normpath(root)
    full = os.path.normpath(os.path.join(base, name))
    if not full.startswith(base + os.sep) or not os.path.isfile(full):
        return ""
    return full


# The loader and brAIn's shell are never a house's copy (`static.FIXED`).
MORPH_FIXED = ("boot.js", "shell.js")


def morph_copies_in_use() -> set[str]:
    """The copies the service says are in use; unreadable is none, which
    draws Morph's own — always a working page."""
    try:
        with open(MORPH_CODE_STATE, encoding="utf-8") as f:
            data = json.load(f)
        return {str(r["name"]) for r in data.get("files") or []
                if isinstance(r, dict) and r.get("status") == "active"}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return set()


def morph_module(name: str) -> str:
    """One of Morph's frontend modules as the Home tab runs it: the house's
    copy while it is in use, Morph's own otherwise; or ""."""
    if name not in MORPH_FIXED and name in morph_copies_in_use():
        own = module_file(MORPH_CODE_DIR, name)
        if own:
            return own
    return module_file(MORPH_FRONTEND, name)


def morph_card(name: str) -> str:
    """A card file from the house's /config/morph/cards, or ""."""
    return module_file(MORPH_CARDS, name)


def allowed_ws(msg) -> str:
    """Why a harness WebSocket message is refused, or "" when it may go.
    Only reads go; the id is the proxy's own."""
    if not isinstance(msg, dict):
        return "not a message"
    kind = str(msg.get("type") or "")
    if kind in READ_COMMANDS:
        return ""
    if kind == "call_service":
        pair = (str(msg.get("domain") or ""), str(msg.get("service") or ""))
        if pair in READ_SERVICES and msg.get("return_response"):
            return ""
    return f"brAIn's preview only reads ({kind or 'unknown'} is refused)"


def _rows(rows, fields: tuple, labels: str = "") -> list[dict]:
    """Each row with these fields alone, a value that is no plain one None."""
    out = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        kept = {k: v if isinstance(v, (str, int, float)) else None
                for k, v in row.items() if k in fields}
        if labels:
            said = row.get(labels)
            kept[labels] = [x for x in (said if isinstance(said, list) else [])
                            if isinstance(x, str) and x in READ_LABELS]
        out.append(kept)
    return out


def passed_on(kind: str, result, rooms=()):
    """What the harness is given of Core's answer to one question, whoever on
    the page asked it: of a registry the fields above and nothing else, and of
    the areas only those in ``rooms``, the names a picture is cleaned of. An
    answer of another shape is an empty one, and a registry not named here is
    none at all."""
    if kind == "config/device_registry/list":
        return _rows(result, DEVICE_FIELDS, "labels")
    if kind == "config/area_registry/list":
        return [a for a in _rows(result, AREA_FIELDS) if a.get("name") in rooms]
    if kind == "config/entity_registry/list_for_display":
        reg = result if isinstance(result, dict) else {}
        kinds = reg.get("entity_categories")
        return {"entity_categories": {
                    k: v for k, v in (kinds if isinstance(kinds, dict) else {}).items()
                    if v in ("config", "diagnostic")},
                "entities": _rows(reg.get("entities"), ENTITY_FIELDS, "lb")}
    return None if kind.startswith("config/") else result


__all__ = ["CARD_FILES", "auth_header", "key_for", "HARNESS", "HA_PRODUCT", "PANELS", "READ_COMMANDS", "allowed_ws",
           "card_file", "ha_base", "ha_init", "ha_targets", "harness_targets", "locate", "module_file", "morph_card",
           "morph_module", "panel_url", "passed_on",
           "product_for", "screen_script", "target"]
