"""A printer never does something that was asked for while the app was stopped.

Home Assistant writes each `bruh_bambu` service call as a file, and the app
picks it up. A call made while the app was stopped has already failed for
whoever made it, so carrying it out when the app next starts is a nozzle
heating, a print starting or G-code running with nobody expecting it. Both
halves are driven here: the integration withdraws what nobody took, and the
bridge refuses what is old or was withdrawn under it.
"""
from __future__ import annotations

import asyncio
import importlib
import importlib.util
import json
import os
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "bruh-bambu-studio"


def _load_bridge():
    spec = importlib.util.spec_from_file_location(
        "bambu_ha_bridge", APP / "integrations" / "ha-bridge.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_integration_bridge():
    """The integration's bridge.py, without the package's Home Assistant imports."""
    package = types.ModuleType("bruh_bambu_under_test")
    package.__path__ = [str(APP / "custom_components" / "bruh_bambu")]
    sys.modules[package.__name__] = package
    return importlib.import_module("bruh_bambu_under_test.bridge")


class LateRequests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.requests = Path(self.tmp.name) / "requests"
        self.responses = Path(self.tmp.name) / "responses"
        self.requests.mkdir()
        self.responses.mkdir()

    def _run_bridge(self, files: dict):
        """Let the app's bridge empty the folder; what it asked the panel for."""
        bridge = _load_bridge()
        bridge.REQ_DIR, bridge.RES_DIR = self.requests, self.responses
        bridge.POLL_INTERVAL = 0
        bridge._log = lambda _message: None
        asked = []
        bridge._forward = lambda method, path, body: (asked.append((path, body)), {"ok": True})[1]
        for name, (kind, payload, age) in files.items():
            path = self.requests / f"{name}.json"
            path.write_text(json.dumps({"id": name, "kind": kind, "payload": payload}))
            os.utime(path, (time.time() - age, time.time() - age))

        async def drive():
            loop = asyncio.create_task(bridge.request_loop())
            while list(self.requests.glob("*.json")) or bridge._TASKS:
                await asyncio.sleep(0)
            loop.cancel()

        asyncio.run(asyncio.wait_for(drive(), 5))
        return asked

    def test_an_old_request_is_refused_and_a_new_one_is_done(self):
        asked = self._run_bridge({
            "old-heat": ("set_temperature", {"target": "nozzle", "temperature": 240}, 7200),
            "old-print": ("print_file", {"file": "clip.gcode.3mf"}, 300),
            "now": ("pause_print", {"printer": "X1C"}, 0),
        })
        self.assertEqual([body["action"] for _path, body in asked], ["pause"])
        # A caller that may still be waiting is told it was not done.
        answer = json.loads((self.responses / "old-print.json").read_text())
        self.assertFalse(answer["ok"])
        self.assertTrue(json.loads((self.responses / "now.json").read_text())["ok"])

    def test_the_integration_withdraws_what_nobody_took(self):
        bridge = _load_integration_bridge()
        bridge.REQUEST_DIR, bridge.RESPONSE_DIR = self.requests, self.responses
        bridge.POLL, bridge.PICKUP_TIMEOUT = 0, 0
        with self.assertRaises(TimeoutError):
            asyncio.run(bridge.send_request("send_gcode", {"gcode": "G28"}))
        self.assertEqual(list(self.requests.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
