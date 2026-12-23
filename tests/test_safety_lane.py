#!/usr/bin/env python3
"""A leak, smoke, CO or gas detector that trips is told to somebody, and the
reminders stop only when the detector says it is over.

Driven through the event bus's own hook, with Home Assistant's service calls
stubbed.
"""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path
from unittest import mock

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "brain" / "panel"))
sys.path.insert(0, str(BASE_DIR / "tests"))

import atomic_write  # noqa: E402
import decision_trail  # noqa: E402
import deliveries  # noqa: E402
import findings_store  # noqa: E402
import ha_data  # noqa: E402
import notify_router  # noqa: E402

from panel_case import PanelCase  # noqa: E402

LEAK = "binary_sensor.sink_leak"
ATTRS = {"friendly_name": "Sink leak", "device_class": "moisture"}


class SafetyLaneCase(PanelCase):
    def setUp(self):
        super().setUp()
        tmp = Path(self.tmp.name)
        srv = self.server
        self._was = [
            (notify_router, "ESCALATION_FILE", str(tmp / "escalations.json")),
            (notify_router, "QUEUE_FILE", str(tmp / "queue.json")),
            (deliveries, "DELIVERIES_FILE", tmp / "deliveries.jsonl"),
            (decision_trail, "TRAIL_FILE", str(tmp / "decisions.jsonl")),
            (ha_data, "send_notification", self.phone),
            (ha_data, "call_core_service", self.core),
            (ha_data, "entity_state", self.state_now),
            (srv, "_findings_notify_target",
             lambda: ("mobile_app_test", "critical")),
            (srv, "_report_async", lambda *a, **k: None),
        ]
        self._was = [(m, k, getattr(m, k), setattr(m, k, v))
                     for m, k, v in self._was]
        srv.SAFETY_TRIPS.clear()
        srv.SAFETY_SUBJECTS.clear()
        srv._SAFETY_LOCKS.clear()
        notify_router._UNSAVED.clear()
        self.sent, self.notices = [], []
        self.phone_works, self.reads = True, {"state": "on",
                                              "attributes": ATTRS}

    def tearDown(self):
        for mod, key, value, _ in self._was:
            setattr(mod, key, value)
        self.server.SAFETY_TRIPS.clear()
        self.server.SAFETY_SUBJECTS.clear()
        super().tearDown()

    async def phone(self, service, title, body, data=None):
        if not self.phone_works:
            raise RuntimeError("Action notify.mobile_app_test not found")
        self.sent.append(body)

    async def core(self, domain, service, data=None, timeout=15):
        if (domain, service) == ("persistent_notification", "create"):
            self.notices.append(data["notification_id"])

    async def state_now(self, entity_id, timeout=15):
        return self.reads

    def change(self, *states):
        """The sensor goes through these states, one after the other; None
        is an entity Home Assistant has not added yet."""
        async def run():
            for old, new in zip(states, states[1:]):
                self.server._note_safety("state_changed", {
                    "entity_id": LEAK,
                    "old_state": old and {"state": old, "attributes": ATTRS},
                    "new_state": {"state": new, "attributes": ATTRS}})
                await asyncio.gather(*self.server._SAFETY_TASKS)
        asyncio.run(run())

    def fill_the_disk(self):
        def write_json(*args, **kwargs):
            raise OSError(28, "No space left on device")
        real = atomic_write.write_json
        atomic_write.write_json = write_json
        self.addCleanup(setattr, atomic_write, "write_json", real)

    def climbing(self):
        return list(notify_router.load_escalations())


class TestATripIsTold(SafetyLaneCase):
    def test_the_phone_is_told_and_reminded(self):
        self.change("off", "on")
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.notices, [])
        self.assertEqual(self.climbing(),
                         [f["ts"] for f in findings_store.list_all()])

    def test_a_phone_that_cannot_be_reached_falls_back_to_home_assistant(self):
        self.phone_works = False
        self.change("off", "on")
        [ts] = self.climbing()
        self.assertEqual(self.notices, [f"brain_safety_{ts}"])
        due = notify_router.next_escalation_at()
        self.assertLessEqual(due - ts, notify_router.RETRY_MIN_S + 5,
                             "tried again soon, not in an hour")

    def test_a_full_disk_is_no_reason_to_tell_nobody(self):
        self.fill_the_disk()
        self.change("off", "on", "off", "on")
        self.assertEqual(len(self.sent), 1, "told, and once")
        self.phone_works = False
        self.server.SAFETY_TRIPS.clear()
        self.change("off", "on")
        self.assertEqual(len(self.notices), 1)

    def test_a_trip_after_the_last_one_was_answered_is_told(self):
        """Within the same minute too, whose card has been answered."""
        def wrong(ts):
            return findings_store.settle_and_clear(ts, "ignored")

        def snooze(ts):
            return findings_store.snooze(ts, time.time() + 9e4)
        for sent, answer in enumerate((wrong, wrong, snooze), 1):
            self.change("off", "on")
            self.assertEqual(len(self.sent), sent)
            self.assertTrue(answer(findings_store.list_all()[0]["ts"]))
            self.change("on", "off")
        self.fill_the_disk()
        self.change("off", "on")
        self.assertEqual(len(self.sent), 4)


class TestWhatEndsTheReminders(SafetyLaneCase):
    def test_a_sensor_that_stops_answering_has_not_cleared(self):
        self.change("off", "on", "unavailable")
        self.assertEqual(len(self.climbing()), 1)
        self.assertIn(LEAK, self.server.SAFETY_SUBJECTS)
        self.change("unavailable", "on")
        self.assertEqual(len(findings_store.list_all()), 1,
                         "one leak is one card")
        self.change("on", "unavailable", "off")
        self.assertEqual(self.climbing(), [])

    def test_a_clear_after_a_restart_still_ends_them(self):
        self.change("off", "on")
        self.server.SAFETY_TRIPS.clear()
        self.change("on", "off")
        self.assertEqual(self.climbing(), [])
        [row] = findings_store.list_all()
        self.assertIn("reported off", row["detail"])

    def still_on_after_a_restart(self) -> list:
        """An hour later by the clock; answers what was climbing before."""
        self.change("off", "on")
        was = self.climbing()
        self.server.SAFETY_TRIPS[LEAK]["at"] -= 3600
        real = self.server._local_now
        with mock.patch.object(self.server, "_local_now",
                               lambda now: real(now + 3600)):
            self.change(None, "on")
        return was

    def test_a_home_assistant_restart_is_not_a_second_leak(self):
        [ts] = self.still_on_after_a_restart()
        self.assertEqual(self.climbing(), [ts])
        self.assertEqual(len(self.sent), 1)
        self.change(None, "off")
        self.assertEqual(self.climbing(), [])

    def test_nor_is_it_with_no_phone_set(self):
        self.server._findings_notify_target = lambda: ("", "critical")
        self.still_on_after_a_restart()
        self.assertEqual(len(self.notices), 1)
        self.change(None, "off")
        [row] = findings_store.list_all()
        self.assertIn("reported off", row["detail"])

    def test_a_dry_sensor_on_a_full_disk_is_not_reminded_about(self):
        self.change("off", "on")
        self.fill_the_disk()
        self.change("on", "off")
        self.assertEqual(self.climbing(), [])

    def test_a_sensor_that_trips_again_at_once_is_reminded_about_again(self):
        self.change("off", "on", "off", "on")
        self.assertEqual(len(findings_store.list_all()), 1)
        self.assertEqual(len(self.climbing()), 1)

    def remind(self):
        rows = notify_router.load_escalations()
        for row in rows.values():
            row["first_at"] -= notify_router.ESCALATION_S[0] + 60
            row["sent_at"] = [row["first_at"]]
        notify_router.save_escalations(rows)
        self.sent.clear()
        return asyncio.run(self.server._escalation_tick())

    def test_a_reminder_that_could_not_be_sent_is_not_used_up(self):
        self.change("off", "on")
        self.phone_works = False
        self.assertEqual(self.remind(), 0)
        [row] = notify_router.load_escalations().values()
        self.assertEqual(len(row["sent_at"]), 1)
        self.phone_works = True
        row.pop("retry_at")
        notify_router.save_escalations({row["ts"]: row})
        self.assertEqual(self.remind(), 1)
        self.assertEqual(len(self.sent), 1)

    def test_a_full_disk_does_not_repeat_a_reminder(self):
        self.change("off", "on")
        self.fill_the_disk()
        self.assertEqual(self.remind(), 1)
        self.assertEqual(asyncio.run(self.server._escalation_tick()), 0)
        self.assertEqual(len(self.sent), 1)

    def test_no_reminder_about_a_sensor_that_reads_clear(self):
        self.change("off", "on")
        self.reads = {"state": "off", "attributes": ATTRS}
        self.assertEqual(self.remind(), 0)
        self.assertEqual((self.sent, self.climbing()), ([], []))


if __name__ == "__main__":
    import unittest
    unittest.main()
