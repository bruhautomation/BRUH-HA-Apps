"""Home Assistant, as this app knows it.

Everything asked of Core is asked as the app's own user, whom the bruh_cast
integration made: not an administrator, allowed on the local network only,
with one long-lived token. A dashboard on a screen is therefore signed in as
somebody who cannot open Settings, whatever is tapped on it.

The Supervisor is asked three things at the default role: which port Core
is on, what this machine's address is, and which ports were published.
"""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import re
import time

import aiohttp

import store
from view import first_part

_LOG = logging.getLogger("cast.house")

FRESH = 60               # how long a list of dashboards is believed
# The panels a screen may show, by what they are: dashboards, Home
# Assistant's own pages that only show things, and the panels that apps and
# integrations add and that do not ask for an administrator. Never Settings,
# Developer tools, a profile, or a page that frames another address.
SHOWN = frozenset({
    "lovelace", "energy", "history", "logbook", "map", "light", "climate", "security", "home",
    "maintenance", "media-browser", "calendar", "todo", "custom", "app"})
NAMES = {"energy": "Energy", "history": "History", "logbook": "Activity", "map": "Map",
         "light": "Lights", "climate": "Climate", "security": "Security", "home": "Home",
         "maintenance": "Maintenance", "media-browser": "Media", "calendar": "Calendar",
         "todo": "To-do lists", "lovelace": "Overview"}
PAGE_NAME = re.compile(r"^[A-Za-z0-9 _-]{1,40}$")
WEB = "web:"             # how a listed web page is written where a path could be


class HouseError(Exception):
    """A sentence for a person: what could not be done, and why."""


class House:
    def __init__(self, session: aiohttp.ClientSession, data: str) -> None:
        self.session = session
        self._access_path = os.path.join(data, "secrets", "access.json")
        self.access = store.read_json(self._access_path, {})
        self._url = os.environ.get("CAST_HA_URL", "").rstrip("/")
        self._panels: dict[str, dict] = {}
        self._panels_at = float("-inf")
        self._views: dict[str, tuple[float, list]] = {}
        self._busy = asyncio.Lock()
        self.refused = False     # Core no longer takes the token
        self.lan = os.environ.get("CAST_LAN", "")
        self.lan6 = ""           # this machine's private IPv6 address, where it has one
        self.core_port = 0       # Home Assistant's own, where it speaks plain http
        self.ports = {"9555/tcp": 9555, "8112/tcp": 8112}
        self._supervisor_at = float("-inf")
        # What the integration says about the TECHO5 devices Home Assistant has.
        self.devices: dict[str, dict] = {}
        self.showed: dict[str, float] = {}      # by node: when Cast last had it open a dashboard
        self.heard_at = 0.0

    # ----------------------------------------------------------- the sign-in

    @property
    def token(self) -> str:
        return str(self.access.get("token", ""))

    @property
    def needs_access(self) -> bool:
        return not self.token or self.refused

    def give_access(self, token: str) -> None:
        self.access = {"token": token, "since": int(time.time())}
        store.write_json(self._access_path, self.access)
        self.refused = False
        self._panels_at = float("-inf")
        self._views.clear()
        _LOG.info("Home Assistant gave this app a sign-in of its own")

    # -------------------------------------------------------- the Supervisor

    async def _supervisor(self, path: str) -> dict:
        token = os.environ.get("SUPERVISOR_TOKEN", "")
        if not token:
            return {}
        try:
            async with self.session.get(f"http://supervisor{path}",
                                        headers={"Authorization": f"Bearer {token}"},
                                        timeout=aiohttp.ClientTimeout(total=10)) as resp:
                return (await resp.json()).get("data") or {} if resp.status == 200 else {}
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            return {}

    async def learn(self) -> None:
        """Where Core is, and where this app is on the network."""
        if time.monotonic() - self._supervisor_at < FRESH * 5:
            return
        self._supervisor_at = time.monotonic()
        core, network, me = await asyncio.gather(*(self._supervisor(p) for p in (
            "/core/info", "/network/info", "/addons/self/info")))
        self.core_port = 0 if core.get("ssl") else int(core.get("port") or 0)
        if core.get("port") and not os.environ.get("CAST_HA_URL"):
            self._url = f"{'https' if core.get('ssl') else 'http'}://homeassistant:{core['port']}"
        if not self._url:
            self._url = "http://homeassistant:8123"
        for iface in sorted(network.get("interfaces") or [], key=lambda i: not i.get("primary")):
            addresses = (iface.get("ipv4") or {}).get("address") or []
            if iface.get("enabled") and addresses:
                self.lan = addresses[0].split("/")[0]
                self.lan6 = next((a.split("/")[0] for a in (iface.get("ipv6") or {}).get("address") or []
                                  if a.lower().startswith(("fc", "fd"))), "")
                break
        if isinstance(me.get("network"), dict):
            self.ports = {name: me["network"].get(name) for name in self.ports}
        if not core and not network:
            self._supervisor_at = time.monotonic() - FRESH * 4      # it did not answer: soon again

    @property
    def url(self) -> str:
        return self._url or "http://homeassistant:8123"

    @property
    def screen_server(self) -> str:
        port = self.ports.get("9555/tcp")
        return f"{self.lan}:{port}" if self.lan and port else ""

    @property
    def viewer_url(self) -> str:
        port = self.ports.get("8112/tcp")
        return f"http://{self.lan}:{port}" if self.lan and port else ""

    @property
    def device_url(self) -> str:
        """The same, as a TECHO5 device takes it: it asks over plain http only where the address is a
        private one, and some homes use numbers that belong to the internet. There it goes through
        Home Assistant (the integration's door.py), which is on this machine's private IPv6 address
        too; a published port of an app is not."""
        try:
            at = ipaddress.ip_address(self.lan)
        except ValueError:
            return self.viewer_url
        if at.is_private or at in ipaddress.ip_network("100.64.0.0/10") or not (self.lan6 and self.core_port):
            return self.viewer_url
        return f"http://[{self.lan6}]:{self.core_port}/api/bruh_cast" if self.viewer_url else ""

    # ------------------------------------------------------------------ Core

    async def ask(self, *commands: dict) -> list:
        """Websocket commands, answered in order. A refused one is None."""
        if not self.token:
            raise HouseError("BRUH Cast is not signed in to Home Assistant yet. Set up its integration "
                             "under Settings › Devices & services.")
        out: dict[int, object] = {}
        try:
            async with asyncio.timeout(20), self.session.ws_connect(
                    f"ws{self.url[4:]}/api/websocket", ssl=False, max_msg_size=32 << 20) as ws:
                await ws.receive_json()
                await ws.send_json({"type": "auth", "access_token": self.token})
                if (await ws.receive_json()).get("type") != "auth_ok":
                    self.refused = True
                    raise HouseError("Home Assistant no longer accepts BRUH Cast's sign-in. "
                                     "The integration gives it a new one within a minute.")
                self.refused = False
                for number, command in enumerate(commands, 1):
                    await ws.send_json({"id": number, **command})
                while len(out) < len(commands):
                    said = await ws.receive_json()
                    if said.get("type") == "result":
                        out[said["id"]] = said.get("result") if said.get("success") else None
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError, TypeError, ValueError) as err:
            raise HouseError("Home Assistant did not answer.") from err
        return [out[n] for n in range(1, len(commands) + 1)]

    async def call(self, domain: str, service: str, data: dict) -> None:
        try:
            async with self.session.post(
                    f"{self.url}/api/services/{domain}/{service}", json=data, ssl=False,
                    headers={"Authorization": f"Bearer {self.token}"},
                    timeout=aiohttp.ClientTimeout(total=20)) as resp:
                if resp.status == 401:
                    self.refused = True
                if resp.status >= 400:
                    raise HouseError(f"Home Assistant refused {domain}.{service} ({resp.status}).")
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise HouseError("Home Assistant did not answer.") from err

    async def panels(self, wanted: str = "") -> dict[str, dict]:
        """What a screen may show: the first part of its path, and its name.
        One that is `wanted` and not listed may have just been made, so then
        the list is asked for again. The last answer stands in while Home
        Assistant is away."""
        async with self._busy:
            fresh = 3 if wanted and wanted not in self._panels else FRESH
            if time.monotonic() - self._panels_at < fresh:
                return self._panels
            try:
                got = (await self.ask({"type": "get_panels"}))[0]
            except HouseError:
                if self._panels:
                    return self._panels
                raise
            panels = {}
            for key, panel in (got or {}).items():
                path = str(panel.get("url_path") or key)
                kind = panel.get("component_name")
                if kind not in SHOWN or panel.get("require_admin") or not first_part("/" + path):
                    continue
                title = panel.get("title") or ""
                if kind in NAMES and (not title or title in (kind, "states", kind.replace("-", "_"))
                                      or title == "media_browser"):
                    title = NAMES[kind]
                panels[path] = {"path": path, "title": str(title or path), "kind": kind,
                                "icon": panel.get("icon") or ""}
            self._panels, self._panels_at = panels, time.monotonic()
            return panels

    async def views(self) -> dict[str, list]:
        """The tabs of each dashboard that has a list of them."""
        panels = await self.panels()
        now = time.monotonic()
        want = [p for p, row in panels.items() if row["kind"] == "lovelace"
                and now - self._views.get(p, (float("-inf"), []))[0] > FRESH]
        if want:
            got = await self.ask(*({"type": "lovelace/config",
                                    "url_path": None if p == "lovelace" else p} for p in want))
            for path, config in zip(want, got):
                rows = []
                for number, view in enumerate((config or {}).get("views") or []):
                    if isinstance(view, dict) and not view.get("subview"):
                        part = str(view.get("path") or number)
                        if first_part("/" + part) == part:
                            rows.append({"path": f"/{path}/{part}",
                                         "title": str(view.get("title") or f"View {number + 1}")})
                self._views[path] = (now, rows)
        return {p: self._views.get(p, (0, []))[1] for p in panels}

    # --------------------------------------------------- the TECHO5 devices

    def heard(self, devices: list) -> None:
        """The integration's list, each held to the shape used here."""
        out = {}
        for row in devices if isinstance(devices, list) else []:
            if not isinstance(row, dict) or not re.fullmatch(r"[a-z0-9_]{1,80}", str(row.get("node", ""))):
                continue
            entities = row.get("entities") if isinstance(row.get("entities"), dict) else {}
            out[row["node"]] = {
                "node": row["node"], "name": str(row.get("name") or row["node"])[:80],
                "area": str(row.get("area") or "")[:80], "online": bool(row.get("online")),
                "mode": str(row.get("mode") or ""),
                "entities": {k: str(v) for k, v in entities.items()
                             if re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", str(v))}}
        self.devices, self.heard_at = out, time.time()

    def device_named(self, name: str) -> dict | None:
        """The device a screen says it is: by its name, or by its node."""
        plain = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
        for row in self.devices.values():
            if plain in (row["node"], re.sub(r"[^a-z0-9]+", "_", row["name"].lower()).strip("_")):
                return row
        return None

    async def device(self, node: str, action: str, **data) -> None:
        """One of the device's own actions. It never says whether it worked,
        so the caller watches for the screen to connect."""
        if node not in self.devices:
            raise HouseError("Home Assistant does not list that device any more.")
        if action.startswith("dashboard_show"):
            self.showed[node] = time.monotonic()
        await self.call("esphome", f"{node}_{action}", data)
