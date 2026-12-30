"""Who may drive a panel.

Every panel listens on the apps' internal network, because the ingress proxy
calls from there, and so does every other app on the machine. Only the proxy
(172.30.32.2, whose callers Home Assistant signed in) and the container itself
may change anything. Another app may read, and anybody else gets nothing.
brAIn, Boxes and Photos are stricter: what they show is the household's own, so
another app may not read it either.
"""

import asyncio
import functools
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import mock

import pytest
import yaml
from aiohttp import web
from aiohttp.test_utils import make_mocked_request
from panel_case import PanelCase

ROOT = Path(__file__).resolve().parent.parent
PROXY, OTHER_APP, LAN = "172.30.32.2", "172.30.33.9", "192.168.1.20"

# app: (a read, writes, POSTs that only draw, GETs that hand over a control)
PANELS = {
    "bruh-print": ("/api/state", ["/api/print", "/api/template/x/print", "/api/settings"],
                   ["/api/preview", "/api/template/x/preview"], []),
    "bruh-bambu-studio": ("/api/state", ["/api/print", "/api/printer/command"], [],
                          ["/websockify"]),
    "bruh-task-manager": ("/api/snapshot", ["/api/app/addon_x/stop", "/api/settings"], [], []),
    "bright": ("/api/status", ["/api/show/start_show"], [], ["/api/live/ws"]),
    "bruh-minecraft-server": ("/api/status", ["/api/command", "/api/stop"], [], []),
    "bruh-twinkly": ("/api/state", ["/api/scan", "/api/looks", "/api/trees/x/power"],
                     ["/api/render"], []),
    "bruh-cast": ("/api/state", ["/api/do/approve", "/api/do/show"], [],
                  ["/api/key", "/api/screens/x/picture"]),
}
# The other panels, and the only writes another app may send them unasked:
# Books keeps a tablet's reading position from any address.
OTHERS = {"boxes": [], "bruh-photos": [], "bruh-browser": [], "bruh-books": ["/api/progress/x"]}


def built(app):
    """The application that panel really builds.

    Its modules have plain names other panels use too, so none of them is
    left behind for the next import.
    """
    folder = ROOT / app / "panel"
    before = dict(sys.modules)
    path = list(sys.path)
    for name in [n for n in sys.modules if (folder / f"{n.split('.')[0]}.py").exists()
                 or (folder / n.split(".")[0] / "__init__.py").exists()]:
        del sys.modules[name]
    sys.modules.setdefault("aiofiles", ModuleType("aiofiles"))
    sys.path.insert(0, str(folder))
    try:
        import server
        build = getattr(server, "build_app", None) or server.make_app
        fake = SimpleNamespace()
        with tempfile.TemporaryDirectory() as data:
            args = {"bruh-print": (fake,), "bruh-task-manager": (fake,), "boxes": (fake,),
                    "bruh-bambu-studio": (fake,), "bruh-browser": (fake, fake),
                    "bruh-books": (f"{data}/library", data, False)}.get(app, ())
            extra = {"ticker": False} if app in ("bruh-bambu-studio", "bruh-browser") else {}
            return build(*args, **extra)
    finally:
        sys.path[:] = path
        for name in set(sys.modules) - set(before):
            if not name.startswith(("aiohttp", "numpy", "PIL")):
                del sys.modules[name]
        sys.modules.update(before)


def gates(app):
    return list(built(app).middlewares)


def asked(chain, panel=None):
    """answered(peer, method, path): does that request reach its handler?"""
    async def handler(_request):
        return web.Response(text="through")

    def answered(peer, method, path, **headers):
        transport = mock.Mock()
        transport.get_extra_info.side_effect = (
            lambda key, default=None: (peer, 40000) if key == "peername" else default)
        # A header the caller writes itself is never who they are.
        request = make_mocked_request(method, path, transport=transport, app=panel,
                                      headers={"X-Forwarded-For": PROXY,
                                               "Host": "127.0.0.1:8093", **headers})
        through = handler
        for gate in reversed(chain):
            through = functools.partial(gate, handler=through)
        return asyncio.run(through(request)).status == 200

    return answered


@pytest.mark.parametrize("app", PANELS)
def test_only_ingress_and_the_container_itself_may_change_anything(app):
    answered = asked(gates(app))
    read, writes, draws, controls = PANELS[app]

    # These listen on IPv4 alone, where the proxy never has the other spelling.
    proxy = (PROXY,) if app in ("bruh-twinkly", "bruh-cast") else (PROXY, f"::ffff:{PROXY}")
    for peer in (*proxy, "127.0.0.1", "::1"):
        assert all(answered(peer, "POST", p) for p in writes + draws), peer
        assert all(answered(peer, "GET", p) for p in [read, "/", *controls]), peer
    assert answered(OTHER_APP, "GET", read) and answered(OTHER_APP, "GET", "/")
    assert all(answered(OTHER_APP, "POST", p) for p in draws)
    assert not any(answered(OTHER_APP, m, p) for p in writes for m in ("POST", "PUT", "DELETE"))
    assert not any(answered(OTHER_APP, "GET", p) for p in controls)
    assert not any(answered(LAN, "GET", p) for p in [read, "/", *controls])
    assert not any(answered(LAN, "POST", p) for p in writes + draws)


def writes_of(panel, but=()):
    """Every route of the panel that writes, read off the panel itself, so one
    added later is held to its door without anybody listing it here. `but` are
    the POSTs that only draw, or check a token of their own."""
    asks = set()
    for route in panel.router.routes():
        path = re.sub(r"\{[^}]*\}", "x", route.resource.canonical)
        methods = ("POST", "PUT", "PATCH", "DELETE") if route.method == "*" else (route.method,)
        asks |= {(method, path) for method in methods if method not in ("GET", "HEAD", "OPTIONS")}
    return sorted(asks - {("POST", path) for path in but})


@pytest.mark.parametrize("app", [*PANELS, *OTHERS])
def test_no_write_a_panel_has_answers_another_app(app):
    panel = built(app)
    answered = asked(panel.middlewares, panel)
    writes = writes_of(panel, PANELS[app][2] if app in PANELS else OTHERS[app])
    assert any(answered(PROXY, *ask) for ask in writes)
    assert [ask for ask in writes if answered(OTHER_APP, *ask)] == []


def test_boxes_shows_another_app_nothing():
    answered = asked(gates("boxes"))
    for ask in (("GET", "/"), ("GET", "/api/state"), ("GET", "/api/export"), ("POST", "/api/act")):
        assert all(answered(peer, *ask) for peer in (PROXY, "127.0.0.1", "::1"))
        assert not any(answered(peer, *ask) for peer in (OTHER_APP, "172.30.32.1", LAN)), ask
    assert answered(OTHER_APP, "GET", "/api/health")


def test_photos_shows_another_app_nothing():
    answered = asked(gates("bruh-photos"))
    for ask in (("GET", "/"), ("GET", "/api/state"), ("GET", "/api/albums/x/thumb/y.jpg"), ("POST", "/api/check")):
        assert all(answered(peer, *ask) for peer in (PROXY, "127.0.0.1", "::1"))
        assert not any(answered(peer, *ask) for peer in (OTHER_APP, "172.30.32.1", LAN)), ask
    assert answered(OTHER_APP, "GET", "/api/health")


@pytest.mark.parametrize("app, variable, action", [
    ("bruh-photos", "PHOTOS_TOKEN_FILE", "/api/ha/action"),
    ("boxes", "BOXES_TOKEN_FILE", "/api/ha/act"),
    ("bruh-twinkly", "TWINKLY_TOKEN_FILE", "/api/ha/action"),
    ("bruh-cast", "CAST_TOKEN_FILE", "/api/ha/do/show")])
def test_home_assistants_own_calls_need_the_token(app, variable, action, tmp_path, monkeypatch):
    token = tmp_path / "api_token"
    monkeypatch.setenv(variable, str(token))
    answered = asked(gates(app))
    # No token written yet is nobody's token, an empty one included.
    for kept in (None, "", "right"):
        if kept is not None:
            token.write_text(kept)
        for peer in (OTHER_APP, PROXY, "127.0.0.1"):
            assert not answered(peer, "POST", action)
            assert not answered(peer, "POST", action, Authorization="Bearer ")
            assert not answered(peer, "POST", action, Authorization="Bearer wrong")
    assert answered(OTHER_APP, "POST", action, Authorization="Bearer right")


def test_every_app_with_a_panel_is_held_to_this():
    """A new app with a panel fails here until its writes are tested too."""
    panels = {file.parent.name for file in ROOT.glob("*/config.yaml")
              if yaml.safe_load(file.read_text()).get("ingress")}
    # brAIn and BRUH Garden have tests of their own below. BRUH Garden's covers its
    # gateway; the token its /api/ha/ routes ask for is checked in the app's
    # own tests (bruh-garden/app, vitest).
    assert panels == {*PANELS, *OTHERS, "brain", "bruh-garden"}


def test_a_website_open_in_bambu_studio_is_not_the_app_itself():
    answered = asked(gates("bruh-bambu-studio"))
    for ask in (("POST", "/api/print"), ("GET", "/websockify"), ("GET", "/api/state")):
        assert answered("127.0.0.1", *ask)
        assert answered("127.0.0.1", *ask, Origin="http://127.0.0.1:8093")
        for site in ("https://makerworld.com", "http://127.0.0.1:9999", "null"):
            assert not answered("127.0.0.1", *ask, Origin=site), site
        # A name of its own that a website points at this container.
        assert not answered("127.0.0.1", *ask, Host="website.example:8093",
                            Origin="http://website.example:8093")
        # Through ingress the page is Home Assistant's, at any address.
        assert answered(PROXY, *ask, Host="ha.example", Origin="https://ha.example")


class BrainsPanel(PanelCase):
    def test_nobody_else_on_the_machine_reaches_brain(self):
        answered = asked(self.server.make_app().middlewares[:1])
        house = [("GET", "/"), ("GET", "/api/memory"), ("GET", "/api/settings"),
                 ("GET", "/terminal/"), ("GET", "/terminal/ws"),
                 ("PUT", "/api/settings"), ("POST", "/api/generate"),
                 ("GET", "/api/ready"), ("GET", "/no/such/page")]
        for peer in (PROXY, f"::ffff:{PROXY}", "127.0.0.1", "::1"):
            assert all(answered(peer, *ask) for ask in house), peer
        for peer in (OTHER_APP, "172.30.32.1", LAN):
            assert not any(answered(peer, *ask) for ask in house), peer
            # The watchdog, and the two routes that check BRUH Browser's token.
            assert answered(peer, "GET", "/api/health")
            assert answered(peer, "GET", "/api/sibling/claude-login")
            assert answered(peer, "POST", "/api/sibling/browser-help")
            assert not answered(peer, "GET", "/api/sibling/claude-login/../../memory")

    def test_no_write_brain_has_answers_another_app(self):
        panel = self.server.make_app()
        answered = asked(panel.middlewares[:1], panel)
        # The one that checks BRUH Browser's token (test_browser_shared_login.py).
        writes = writes_of(panel, ["/api/sibling/browser-help"])
        assert all(answered(PROXY, *ask) for ask in writes)
        assert [ask for ask in writes if answered(OTHER_APP, *ask)] == []

    def test_a_website_open_in_brains_own_browser_is_not_brain(self):
        answered = asked(self.server.make_app().middlewares[:1])
        for ask in (("GET", "/terminal/ws"), ("POST", "/api/generate"), ("PUT", "/api/settings")):
            assert answered("127.0.0.1", *ask, Host="localhost:8099")
            assert answered("127.0.0.1", *ask, Host="127.0.0.1:8099", Origin="http://127.0.0.1:8099")
            for site in ("https://website.example", "http://127.0.0.1:9999", "null"):
                assert not answered("127.0.0.1", *ask, Host="127.0.0.1:8099", Origin=site), site
            assert not answered("127.0.0.1", *ask, Host="website.example:8099")
            assert answered(PROXY, *ask, Host="ha.example", Origin="https://ha.example")


GATEWAY = """
import http from 'node:http';
import { callerOf, createGateway } from %s;
const app = http.createServer((q, s) => { q.resume(); s.end('through'); });
await new Promise((r) => app.listen(0, '127.0.0.1', r));
const out = [];
for (const [peer, method, path, body] of JSON.parse(process.argv[2])) {
  const gate = createGateway({ base: '/b', upstream: app.address().port, who: () => callerOf(peer) });
  await new Promise((r) => gate.listen(0, '127.0.0.1', r));
  out.push(await new Promise((r) => {
    const q = http.request({ host: '127.0.0.1', port: gate.address().port, method, path },
      (s) => { s.resume(); r(s.statusCode === 200); });
    q.end(body);
  }));
  gate.close();
}
console.log(JSON.stringify(out));
process.exit(0);
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node runs BRUH Garden's gateway")
def test_garden_lets_another_app_read_and_change_nothing(tmp_path):
    select, delete = '{"table":"crops","action":"select"}', '{"table":"crops","action":"delete"}'
    asked = [
        # peer, method, path, body, gets through
        (PROXY, "POST", "/api/db", delete, True),
        ("127.0.0.1", "POST", "/api/db", delete, True),
        (OTHER_APP, "GET", "/crops", "", True),
        (OTHER_APP, "POST", "/api/db", select, True),
        (OTHER_APP, "POST", "/api/db", delete, False),
        (OTHER_APP, "POST", "/api/ha/../db", delete, False),
        (OTHER_APP, "POST", "/api/ha/%2e%2e/db", delete, False),
        (OTHER_APP, "POST", "/crops", "x", False),
        (LAN, "GET", "/crops", "", False),
        (LAN, "POST", "/api/db", select, False),
        # Home Assistant's own calls carry a token, which the app checks.
        ("172.30.32.1", "POST", "/api/ha/action", "{}", True),
    ]
    script = tmp_path / "ask.mjs"
    script.write_text(GATEWAY % json.dumps((ROOT / "bruh-garden/gateway/gateway.mjs").as_uri()))
    done = subprocess.run(["node", str(script), json.dumps([a[:4] for a in asked])],
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == [a[4] for a in asked]
