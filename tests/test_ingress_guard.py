"""Who may drive a panel.

Every panel listens on the apps' internal network, because the ingress proxy
calls from there, and so does every other app on the machine. Only the proxy
(172.30.32.2, whose callers Home Assistant signed in) and the container itself
may change anything. Another app may read, and anybody else gets nothing.
brAIn is stricter: what it shows is the household's conversations, so another
app may not read it either.
"""

import asyncio
import functools
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import mock

import pytest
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
}


def gates(app):
    """The middlewares of the application that panel really builds.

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
        args = {"bruh-print": (SimpleNamespace(),), "bruh-task-manager": (SimpleNamespace(),),
                "bruh-bambu-studio": (SimpleNamespace(),)}.get(app, ())
        extra = {"ticker": False} if app == "bruh-bambu-studio" else {}
        return list(server.build_app(*args, **extra).middlewares)
    finally:
        sys.path[:] = path
        for name in set(sys.modules) - set(before):
            if not name.startswith(("aiohttp", "numpy", "PIL")):
                del sys.modules[name]
        sys.modules.update(before)


def asked(chain):
    """answered(peer, method, path): does that request reach its handler?"""
    async def handler(_request):
        return web.Response(text="through")

    def answered(peer, method, path, **headers):
        transport = mock.Mock()
        transport.get_extra_info.side_effect = (
            lambda key, default=None: (peer, 40000) if key == "peername" else default)
        # A header the caller writes itself is never who they are.
        request = make_mocked_request(method, path, transport=transport,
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

    for peer in (PROXY, f"::ffff:{PROXY}", "127.0.0.1", "::1"):
        assert all(answered(peer, "POST", p) for p in writes + draws), peer
        assert all(answered(peer, "GET", p) for p in [read, "/", *controls]), peer
    assert answered(OTHER_APP, "GET", read) and answered(OTHER_APP, "GET", "/")
    assert all(answered(OTHER_APP, "POST", p) for p in draws)
    assert not any(answered(OTHER_APP, m, p) for p in writes for m in ("POST", "PUT", "DELETE"))
    assert not any(answered(OTHER_APP, "GET", p) for p in controls)
    assert not any(answered(LAN, "GET", p) for p in [read, "/", *controls])
    assert not any(answered(LAN, "POST", p) for p in writes + draws)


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


@pytest.mark.skipif(not shutil.which("node"), reason="node runs GardenRX's gateway")
def test_gardenrx_lets_another_app_read_and_change_nothing(tmp_path):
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
    script.write_text(GATEWAY % json.dumps((ROOT / "gardenrx/gateway/gateway.mjs").as_uri()))
    done = subprocess.run(["node", str(script), json.dumps([a[:4] for a in asked])],
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == [a[4] for a in asked]
