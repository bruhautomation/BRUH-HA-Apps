"""BRUH Task Manager: what may be ended, and who may read a command line.

End is offered only inside an app, wherever the Supervisor keeps that app's
data, never on what keeps an app or the machine running. A switch turned off
stays off while the Supervisor does not answer. And another app on the
machine gets the figures but not the processes.
"""
import asyncio
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiohttp.test_utils import make_mocked_request

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from task_manager_fake import FakeProc, house  # noqa: E402

NAMES = ("apps", "procs", "policy", "settings", "ending", "machine", "busiest",
         "ingress_guard", "runaway", "server")


def load():
    """The panel's modules, leaving neither their short names nor their folder
    behind for another add-on's test."""
    before, path, out = {n: sys.modules.pop(n, None) for n in NAMES}, list(sys.path), {}
    for name in NAMES:
        spec = importlib.util.spec_from_file_location(
            name, ROOT / "bruh-task-manager" / "panel" / f"{name}.py")
        sys.modules[name] = out[name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(out[name])
    sys.path[:] = path
    for name, module in before.items():
        sys.modules.pop(name, None)
        if module is not None:
            sys.modules[name] = module
    return out


M = load()


class SilentSupervisor:
    """Answers once, then refuses, the way it does during a backup."""

    def __init__(self, options):
        self.options = options

    async def get(self, _path, **_kwargs):
        if self.options is None:
            raise M["apps"].SupervisorError("System is not ready with state: freeze")
        options, self.options = self.options, None
        return {"options": options, "protected": False}

    async def post(self, _path, **_kwargs):
        return {}


class TestTaskManager(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_only_an_apps_own_programs_may_be_ended(self):
        procs, mounts = house()
        for number, where in enumerate(("apps", "addons")):
            with self.subTest(where=where):
                moved = {k: v.replace("/apps/data/", f"/{where}/data/")
                         .replace("/addons/data/", f"/{where}/data/") for k, v in mounts.items()}
                fake = FakeProc(str(self.folder / str(number)), procs, moved)
                sampler = M["procs"].ProcessSampler(fake.root, self_pid=901, hz=100, ncpu=4)
                groups = sampler.sample()["groups"]
                may = {(g["slug"], p["name"]) for g in groups for p in g["procs"]
                       if M["policy"].verdict(p, g, level2_active=True, ending_on=True)[0]}
                self.assertEqual({("core_mosquitto", "mosquitto"), ("a0d7b954_vscode", "node")}, may)

    def test_a_silent_supervisor_does_not_turn_ending_back_on(self):
        file = self.folder / "options.json"
        file.write_text(json.dumps({"allow_ending_processes": True, "protected_processes": []}))
        options = M["settings"].Options(
            SilentSupervisor({"allow_ending_processes": False, "protected_processes": ["node"]}),
            path=str(file))
        for _ in range(2):
            asyncio.run(options.refresh(force=True))
            self.assertFalse(options.values["allow_ending_processes"])
            self.assertEqual(["node"], options.values["protected_processes"])

    def test_a_switch_turned_off_is_off_though_nothing_answers_after(self):
        options = M["settings"].Options(SilentSupervisor({"allow_ending_processes": True}),
                                        path=str(self.folder / "none.json"))
        options.values["allow_ending_processes"] = True
        asyncio.run(options.update({"allow_ending_processes": False}))
        self.assertFalse(options.values["allow_ending_processes"])

    def test_what_keeps_an_app_running_is_never_offered_end(self):
        app = {"kind": "addon", "name": "Mosquitto broker", "slug": "core_mosquitto"}

        def may(name, cmd):
            return M["policy"].verdict({"name": name, "cmd": cmd, "ns_pid": 40}, app,
                                       level2_active=True, ending_on=True)[0]
        for full in M["policy"].SUPERVISION:
            with self.subTest(name=full):  # the kernel keeps 15 characters of a name
                self.assertFalse(may(full[:15], ""))
                self.assertFalse(may("main", f"/package/admin/s6/command/{full} -v 0"))
        self.assertTrue(may("mosquitto", "/usr/sbin/mosquitto -c /etc/mosquitto.conf"))

    def test_another_app_never_gets_the_processes(self):
        monitor = mock.Mock(snapshot={"machine": {}}, process_view={"groups": ["secret"]})
        app = M["server"].web.Application()
        app[M["server"].MONITOR] = monitor
        for peer, sees in (("172.30.32.2", True), ("127.0.0.1", True), ("172.30.33.9", False)):
            transport = mock.Mock()
            transport.get_extra_info.side_effect = (
                lambda key, default=None, peer=peer: (peer, 1) if key == "peername" else default)
            request = make_mocked_request("GET", "/api/snapshot?processes=1", app=app, transport=transport,
                                          headers={"X-Forwarded-For": "172.30.32.2"})
            body = json.loads(asyncio.run(M["server"].h_snapshot(request)).body)
            with self.subTest(peer=peer):
                self.assertIn("machine", body)
                self.assertEqual("processes" in body, sees)


if __name__ == "__main__":
    unittest.main()
