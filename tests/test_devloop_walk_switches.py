"""The Walkthrough's per-app switches are what decides where Claude runs
are spent, a Screens pass that could not look must say so, and a report
waiting for Send stays in the house.

Three of the development loop's own gates: an app the owner did not switch
on is never looked at on a schedule (autopilot included), and a stream
that failed to look leaves a row the Faults stream files rather than a
silence that reads as a clean result, and the canary, which waits for
nobody's press, never carries the words of a report that does.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "brain" / "panel"))

import devloop  # noqa: E402
from devloop import canary, upstream  # noqa: E402

APPS = [{"key": "brain", "installed": True, "version": "9.9.9"},
        {"key": "morph", "installed": True, "version": "9.9.9"},
        {"key": "bright", "installed": True, "version": "1.2.0"},
        {"key": "bruh-garden", "installed": False, "version": ""}]


class DevloopCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        old = devloop.DATA_DIR
        devloop.DATA_DIR = Path(tmp.name)
        self.addCleanup(setattr, devloop, "DATA_DIR", old)


class TestWalkSwitches(DevloopCase):
    def test_autopilot_does_not_switch_the_other_apps_on(self):
        settings = devloop.save_settings({"enabled": True, "autopilot": True})
        self.assertTrue(all(settings["streams"].values()))
        self.assertEqual([k for k, on in settings["walks"].items() if on],
                         ["brain", "morph"])
        self.assertEqual(upstream.walks_due(APPS, settings["walks"]),
                         ["brain", "morph"])

    def test_only_switched_on_installed_apps_with_a_new_version_are_owed(self):
        walks = devloop.save_settings(
            {"walks": {"bright": True, "bruh-garden": True}})["walks"]
        self.assertEqual(upstream.walks_due(APPS, walks), ["brain", "morph", "bright"])
        upstream.note_walk("brain", "9.9.9", 2, now=100.0)
        upstream.note_walk("morph", "9.9.8", 0, now=50.0)
        # brAIn's version was looked at; Morph's was not; BRight never was,
        # so it goes first. The stream's own Run looks at all three again.
        self.assertEqual(upstream.walks_due(APPS, walks), ["bright", "morph"])
        self.assertEqual(upstream.walks_due(APPS, walks, None, True),
                         ["bright", "morph", "brain"])

    def test_a_failed_look_is_still_owed_and_goes_to_the_back(self):
        walks = devloop.load_settings()["walks"]
        upstream.note_walk("brain", "9.9.9", 0, "the run failed", now=200.0)
        self.assertEqual(upstream.walks_due(APPS, walks), ["morph", "brain"])

    def test_an_unknown_app_is_refused(self):
        with self.assertRaises(ValueError):
            devloop.save_settings({"walks": {"somebody-elses-addon": True}})


class TestAReportWaitingForSend(DevloopCase):
    def canary_body(self, state: str) -> tuple[dict, str]:
        items = {"f1": {"fp": "f1", "stream": "faults", "state": state, "seen": 3,
                        "first_seen": 200.0, "what": "Runs of the nursery study keep failing"}}
        data = {"products": {}, "starts": []}
        canary.observe(data, {"brAIn": "1.0.0"}, 50.0)
        canary.observe(data, {"brAIn": "1.0.1"}, 100.0)
        rows = canary.rows_for(data, items=items, settled=[], window_s=86400.0, now=400.0)
        return rows[0]["canary"], rows[0]["body"]

    def test_the_canary_counts_the_fault_and_leaves_its_words_at_home(self):
        block, body = self.canary_body("pending")
        self.assertEqual((block["verdict"], [f["fp"] for f in block["new_faults"]]),
                         ("regressed", ["f1"]))
        self.assertNotIn("nursery", body + str(block))
        block, body = self.canary_body("sent")
        self.assertIn("nursery", body)


class TestAScreensPassThatCouldNotLook(DevloopCase):
    def test_it_is_a_fault_row_until_a_capture_succeeds(self):
        devloop.save_settings({"enabled": True, "streams": {"screens": True}})
        upstream.note_blind("screens", "capture", "Timeout 900s")
        upstream.note_blind("screens", "capture", "Timeout 900s")
        rows = upstream.blind_rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["where"], "Screens")
        self.assertIn("2 tries", rows[0]["detail"])
        self.assertIn("screens", upstream.blind_notes())
        # One fingerprint per reason class, whatever the error said.
        first = upstream.fingerprint(rows[0]["where"], rows[0]["what"])
        upstream.note_blind("screens", "capture", "Connection reset")
        again = upstream.blind_rows()[0]
        self.assertEqual(upstream.fingerprint(again["where"], again["what"]), first)
        upstream.note_photographed("9.9.9")
        self.assertEqual(upstream.blind_rows(), [])
        self.assertEqual(upstream.blind_notes(), {})

    def test_a_release_not_photographed_is_owed_after_the_gap_not_the_week(self):
        devloop.save_settings({"enabled": True, "streams": {"screens": True}})
        now = 1_800_000_000.0
        upstream.ingest("faults", [], {"versions": {"addon": "9.9.9"}}, now=now)
        gap = upstream.SCREENS_RELEASE_GAP_H * 3600
        upstream.mark_run("screens", now - gap + 60)
        self.assertNotIn("screens", upstream.due_streams(now))
        upstream.mark_run("screens", now - gap - 60)
        self.assertIn("screens", upstream.due_streams(now))
        upstream.note_photographed("9.9.9", now)
        self.assertNotIn("screens", upstream.due_streams(now))


if __name__ == "__main__":
    unittest.main()
