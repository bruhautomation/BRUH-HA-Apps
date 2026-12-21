#!/usr/bin/env python3
"""brAIn's own MCP server for Claude: the door and the bridge behind it.

The door (`custom_components/brain/connector.py`) is the only thing between
the internet and the house's tools besides Home Assistant's own sign-in,
so what it refuses is driven here: off refuses, a signed-in person who is
not an administrator is refused, and only on + administrator goes through.

The bridge (`integrations/connector-bridge.py`) is driven over its own
request handling with a stand-in MCP server, and once with the real one:
a wrong token is refused, a session is only what `initialize` opened, a
lost session is the protocol's 404, the switch going off ends them all,
and a connector session runs on its own channel with nothing of voice's
or a Resident's in its environment.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tests"))

from brain_ha_env import load_integration  # noqa: E402

BRIDGE_PATH = REPO / "brain" / "integrations" / "connector-bridge.py"
MCP_SERVER = REPO / "brain" / "ha-mcp-server" / "ha_mcp_server.py"
TOKEN = "t" * 64

# A stand-in MCP server: answers initialize with an old version (as the
# real one does), echoes its channel and environment on a tool call, says
# nothing to a notification.
FAKE_SERVER = r'''
import json, os, sys
for line in sys.stdin:
    msg = json.loads(line)
    if "id" not in msg:
        continue
    if msg["method"] == "initialize":
        result = {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}},
                  "serverInfo": {"name": "home-assistant", "version": "1.0.0"}}
    elif msg["method"] == "tools/call":
        result = {"content": [{"type": "text", "text": json.dumps({
            "channel": os.environ.get("BRAIN_CHANNEL"),
            "env": sorted(k for k in os.environ if k.startswith("BRAIN_")),
            "args": msg["params"].get("arguments")})}]}
    else:
        result = {}
    print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}), flush=True)
'''


@pytest.fixture(scope="module")
def connector():
    pkg = load_integration()
    return importlib.import_module(f"{pkg.__name__}.connector")


@pytest.fixture(scope="module")
def bridge_mod():
    spec = importlib.util.spec_from_file_location("connector_bridge", BRIDGE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def bridge(bridge_mod, tmp_path):
    script = tmp_path / "fake_server.py"
    script.write_text(FAKE_SERVER)
    made = bridge_mod.Bridge(TOKEN, [sys.executable, str(script)],
                             bridge_mod.child_env, max_sessions=2)
    yield made
    made.close_all()


def _rpc(method, msg_id=1, **params):
    return json.dumps({"jsonrpc": "2.0", "id": msg_id, "method": method,
                       "params": params}).encode()


def _post(bridge, body, sid="", token=TOKEN):
    headers = {"x-bruh-token": token}
    if sid:
        headers["mcp-session-id"] = sid
    return bridge.handle("POST", headers, body)


def _open(bridge, version="2025-06-18"):
    status, headers, answer = _post(bridge, _rpc("initialize", protocolVersion=version))
    assert status == 200
    return headers["Mcp-Session-Id"], answer


# ---------------------------------------------------------------------------
# The door
# ---------------------------------------------------------------------------


def test_door_refuses_while_the_switch_is_off(connector):
    admin = SimpleNamespace(is_admin=True, is_active=True)
    assert connector.door_verdict(False, admin) == connector.OFF
    assert connector.door_verdict(False, None) == connector.OFF


def test_door_refuses_anyone_who_is_not_an_administrator(connector):
    person = SimpleNamespace(is_admin=False, is_active=True)
    assert connector.door_verdict(True, person) == connector.NOT_ADMIN
    assert connector.door_verdict(True, None) == connector.NOT_ADMIN
    gone = SimpleNamespace(is_admin=True, is_active=False)
    assert connector.door_verdict(True, gone) == connector.NOT_ADMIN


def test_door_lets_an_administrator_through_when_on(connector):
    admin = SimpleNamespace(is_admin=True, is_active=True)
    assert connector.door_verdict(True, admin) is None


def test_switch_state_is_what_the_door_reads(connector):
    hass = SimpleNamespace(data={})
    assert connector.is_on(hass) is False
    hass.data[connector.DOMAIN] = {connector.ON_KEY: True}
    assert connector.is_on(hass) is True


def test_refusal_is_a_json_rpc_error_for_the_same_request(connector):
    body = connector.refusal_body(connector.OFF, _rpc("tools/call", msg_id=7))
    assert body["id"] == 7 and "switched off" in body["error"]["message"]
    assert connector.refusal_body(connector.OFF, b"not json")["id"] is None


def test_bridge_address_is_read_only_when_complete(connector, tmp_path):
    assert connector.read_bridge_config(str(tmp_path)) is None
    (tmp_path / "connector_endpoint.json").write_text(
        json.dumps({"host": "addon-host", "port": 8097}))
    assert connector.read_bridge_config(str(tmp_path)) is None  # no token yet
    (tmp_path / "connector_token").write_text(TOKEN + "\n")
    assert connector.read_bridge_config(str(tmp_path)) == (
        "http://addon-host:8097", TOKEN)


# ---------------------------------------------------------------------------
# The bridge
# ---------------------------------------------------------------------------


def test_bridge_refuses_a_wrong_or_missing_token(bridge):
    assert _post(bridge, _rpc("initialize"), token="wrong")[0] == 401
    assert bridge.handle("POST", {}, _rpc("initialize"))[0] == 401
    assert bridge.sessions == {}


def test_initialize_opens_a_session_and_answers_the_clients_version(bridge):
    sid, answer = _open(bridge, "2025-06-18")
    assert sid in bridge.sessions
    assert answer["result"]["protocolVersion"] == "2025-06-18"
    assert answer["result"]["serverInfo"]["name"] == "brAIn"
    _, unknown = _open(bridge, "1999-01-01")
    assert unknown["result"]["protocolVersion"] == "2025-03-26"


def test_a_message_without_a_session_is_the_protocols_404(bridge):
    status, _, answer = _post(bridge, _rpc("tools/list"), sid="nope")
    assert status == 404 and answer["error"]["code"] == -32001


def test_tool_call_runs_on_the_connector_channel(bridge, bridge_mod, monkeypatch,
                                                 tmp_path):
    # Everything voice, a Resident or the chat put in the environment is
    # dropped; the conversations grant is the connector's own, from the key.
    for name in ("BRAIN_ASSIST_ACCESS", "BRAIN_EXPOSED_ONLY", "BRAIN_CAMERA_GRANT",
                 "BRAIN_CONVERSATIONS"):
        monkeypatch.setenv(name, "1")
    monkeypatch.setenv("BRAIN_CHANNEL", "voice")
    key = tmp_path / "key"
    key.write_text("k" * 43 + "\n")
    monkeypatch.setattr(bridge_mod, "CONVERSATIONS_KEY_FILE", str(key))
    sid, _ = _open(bridge)
    status, _, answer = _post(bridge, _rpc("tools/call", msg_id=5, name="x",
                                           arguments={"a": 1}), sid=sid)
    assert status == 200 and answer["id"] == 5
    seen = json.loads(answer["result"]["content"][0]["text"])
    assert seen["channel"] == "connector" and seen["args"] == {"a": 1}
    assert "BRAIN_ASSIST_ACCESS" not in seen["env"]
    assert "BRAIN_EXPOSED_ONLY" not in seen["env"]
    assert "BRAIN_CAMERA_GRANT" not in seen["env"]
    assert "BRAIN_CONVERSATIONS_KEY" in seen["env"]


def test_a_notification_is_accepted_without_an_answer(bridge):
    sid, _ = _open(bridge)
    note = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode()
    assert _post(bridge, note, sid=sid)[0] == 202


def test_batches_and_junk_are_refused(bridge):
    assert _post(bridge, b"[]")[0] == 400
    assert _post(bridge, b"{nope")[0] == 400


def test_delete_ends_the_session(bridge):
    sid, _ = _open(bridge)
    headers = {"x-bruh-token": TOKEN, "mcp-session-id": sid}
    assert bridge.handle("DELETE", headers, b"")[0] == 204
    assert _post(bridge, _rpc("tools/list"), sid=sid)[0] == 404


def test_switching_off_ends_every_open_session(bridge):
    first, _ = _open(bridge)
    second, _ = _open(bridge)
    procs = [bridge.sessions[s].proc for s in (first, second)]
    assert bridge.close_all() == 2
    assert all(p.wait(timeout=5) is not None for p in procs)
    assert _post(bridge, _rpc("tools/list"), sid=first)[0] == 404


def test_sessions_are_capped_by_ending_the_least_recently_used(bridge):
    oldest, _ = _open(bridge)
    _open(bridge)
    _open(bridge)
    assert len(bridge.sessions) == 2 and oldest not in bridge.sessions


def test_the_real_server_offers_its_tools_but_not_the_chats_buttons(bridge_mod):
    made = bridge_mod.Bridge(TOKEN, [sys.executable, str(MCP_SERVER)],
                             bridge_mod.child_env)
    try:
        sid, answer = _open(made)
        assert answer["result"]["capabilities"].get("tools") is not None
        status, _, listed = _post(made, _rpc("tools/list", msg_id=2), sid=sid)
        names = {t["name"] for t in listed["result"]["tools"]}
        assert status == 200 and "get_entity_state" in names
        assert "offer_resolutions" not in names
        # The person ends a finding in words here, and only here.
        assert "end_finding" in names
    finally:
        made.close_all()


def _mcp_module():
    spec = importlib.util.spec_from_file_location("ha_mcp_server_connector_t", MCP_SERVER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_no_other_run_ends_a_finding_for_a_person(monkeypatch):
    mcp = _mcp_module()
    posted = []
    monkeypatch.setattr(mcp, "_panel_post", lambda path, body, timeout=60:
                        posted.append((path, body)) or {"ok": True})
    for channel in ("chat", "terminal", "voice", "insight", ""):
        monkeypatch.setenv("BRAIN_CHANNEL", channel)
        names = {t["name"] for t in mcp.tools_for_channel()}
        assert "end_finding" not in names, channel
        assert "error" in mcp.handle_tool_call(
            "end_finding", {"ts": 1, "ending": "done"}), channel
    assert posted == []
    monkeypatch.setenv("BRAIN_CHANNEL", "connector")
    out = mcp.handle_tool_call("end_finding", {"ts": 17, "ending": "not_a_problem",
                                               "note": "the pump runs at night"})
    assert out.get("ended") is True
    assert posted == [("/api/finding/17/wrong", {"note": "the pump runs at night"})]
    assert "error" in mcp.handle_tool_call("end_finding", {"ts": 17, "ending": "delete"})
