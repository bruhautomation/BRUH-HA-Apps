"""Nothing credential-shaped leaves the house.

Reports, captures, the journal and the development loop's issues all leave
the box (a file somebody pastes, an issue in a repository). Every one of
them goes through a redactor first; this holds each redactor to the same
credential shapes.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from unittest import mock

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "brain" / "panel"))

import automation_writer  # noqa: E402
import capture  # noqa: E402
import esphome  # noqa: E402
import journal  # noqa: E402
import reports  # noqa: E402
from devloop import upstream  # noqa: E402

SECRETS = (
    "sk-ant-oat01-AbCdEfGhIjKlMnOpQrStUv",
    "Bearer abcdef0123456789abcdef",
    "eyJhbGciOiJIUzI1NiIsInR5cCI6.eyJzdWIiOiIxMjM0NTY3ODkw.SflKxwRJSMeKKF2QT4fw",
    "accountId: 884213",
)
# What a log line or an error really carries, and the part that may not
# leave: a login in a url, a value named by the word in front of it, a url
# that is itself a key, and what says who lives here and where.
NAMED = (
    ("Error opening stream (rtsp://admin:Hunter2pass@192.168.1.44:554/s1)", "Hunter2pass"),
    ("rtsp://admin:12345@10.0.0.1/h264", "12345"),
    ("cannot connect to https://admin:S3cret/Pw@nas.local:5001/api", "S3cret"),
    ("login failed password=Tr0ub4dor user=x", "Tr0ub4dor"),
    ("mqtt password: sunflower", "sunflower"),
    ("{'access_token': 'abcdef1234567890', 'password': \"it's mine\"}", "mine"),
    ('{"password": "ab\\"cd ef"}', "cd ef"),
    ('{\\"password\\": \\"Tr0ub\\"}', "Tr0ub"),
    ('{"password": 12345}', "12345"),
    ("expected str for dictionary value 'mqtt->password', got 99887766", "99887766"),
    ("the password is Welcome2OurHouse!", "Welcome2"),
    ("Authorization: Basic YWRtaW46aHVudGVyMg==", "YWRtaW46"),
    ("authorization: bearer abcdefghijklmnop12345", "abcdefghijklmnop"),
    ("key sk-proj-abcdefghijklmnopqrstuvwxyz0123456789", "sk-proj-abc"),
    ("url='https://api.example.com/x?lat=40.7128&lon=-74.0060&appid="
     "0123456789abcdef0123456789abcdef'", "0123456789abcdef"),
    ("https://api.example.com/x?lat=40.7128&lon=-74.0060", "74.0060"),
    ("SUPERVISOR_TOKEN=0a1b2c3d4e5f60718293a4b5c6d7e8f9", "0a1b2c3d"),
    ("POST /api/webhook/1b2c3d4e5f60718293a4b5c6d7e8f9a0 failed", "1b2c3d4e"),
    ("https://api.telegram.org/bot123456789:AAEhBOweik6ad6PsVdfYxxGZ-abcdef_12/send", "AAEhBO"),
    ("https://discord.com/api/webhooks/123456789012345678/AbCdEfGhIjKlMnOp", "AbCdEf"),
    ("service lock.unlock {'code': '4821'}", "4821"),
    ("alarm code 4821 rejected", "4821"),
    ('{"latitude": 40.7128, "longitude": -74.006}', "40.7128"),
    ("https://abcdefghij1234567890abcdefghij12.ui.nabu.casa", "abcdefghij"),
    ("https://smithfamily.duckdns.org:8123", "smithfamily"),
    ("Login failed for jane.smith@example.com", "jane.smith"),
    ("sms to +1 (555) 234-5678 failed", "234-5678"),
    ("driver at 1420 Maple Street, Springfield", "Maple"),
    ("wifi_password: correct horse battery", "battery"),
    ("lock.unlock {'code': 4821}", "4821"), ("entity_id: lock.front, code: 4821", "4821"),
    ("Failed to disarm with code 4821", "4821"),
    ("http://10.0.0.2/snap.cgi?loginuse=a&loginpas=Qwerty12", "Qwerty12"),
    ("Cookie: ingress_session=9f8e7d6c5b4a392817069f8e7d6c5b4a", "9f8e7d6c"),
    ("s2_access_control_key: 0A1B2C3D4E5F60718293A4B5C6D7E8F9", "0A1B2C3D"),
    ("key: \"" + "aB3d" * 10 + "aB3=\"", "aB3daB3d"),
    ("long-lived token abcdef0123456789abcdef0123456789", "abcdef01"),
    ("https://calendar.google.com/calendar/ical/jane.smith%40gmail.com/"
     "private-0123456789abcdef0123456789abcdef/basic.ics", "0123456789abcdef"),
    ("ical/jane.smith%40gmail.com/x", "jane.smith"),
    ("HomeKit pairing code 031-45-154", "031-45-154"),
    ("invalid authentication from host (81.2.69.142)", "81.2.69"),
    ("invalid authentication from 142-69-2-81.isp.example.net (81.2.69.142)", "142-69-2-81"),
    ("invalid authentication from 2a02:6b8:1:2::1f2b (2a02:6b8:1:2::1f2b)", "2a02:6b8"),
    ("'local_key': \"a'b#c&1234567890\"", "1234567890"),
    ("incorrect password 'sunny day' for user admin", "sunny"),
    ("Kennwort: geheim", "geheim"), ("vin: 5YJ3E1EA7KF000001", "5YJ3E1EA7KF"),
)
# The words round a credential, and the figures that look like one.
ORDINARY = (
    "the password is wrong", "password: wrong", "token: expired, sign in again",
    "tokens: 1234567890", "cost_per_token: 0.00000125",
    "input_text.wifi_password: unknown", "password: !secret mqtt_password",
    "http://192.168.1.10:8123/api/states", "Basic authentication failed",
    "status code: 4031", "2026-12-23 10:00:00 +0100",
    "session_id: 0a1b2c3d-1111-2222-3333-444455556666",
    "doctor pass: 33 warn: 2 fail: 0", "5 cards in a row",
    "resets 3pm (America/New_York)", "playwright@1.2.3",
    "WebSocket closed code=1006", '{"code": 10009, "msg": "token invalid"}',
    "Shelly firmware 1.33.1.1 to 1.34.0.2", "login attempt from 192.168.1.44",
    "Claude usage limit reached|1760000000", "PWD=/data/home",
    "device_id: 0a1b2c3d4e5f60718293a4b5c6d7e8f9",
    "login attempt from tablet (192.168.1.44)", "fe80::1ff:fe23:4567:890a",
    "resolver 2606:4700:4700::1111", "no secret for password 'mqtt_password'",
)
REDACTORS = (("capture", capture.redact), ("journal", journal.scrub),
             ("reports", reports.redact), ("upstream", upstream.scrub))


def leaked(secret: str, out: str) -> bool:
    # The label ("Bearer", "accountId:") may stay; the value may not.
    return secret.split()[-1] in out


class TestEveryRedactor(unittest.TestCase):
    def test_a_credential_in_prose_is_taken_out(self):
        for secret in SECRETS:
            for name, fn in REDACTORS:
                with self.subTest(secret=secret[:12], redactor=name):
                    out = fn(f"Login refused: {secret} by the cloud")
                    self.assertFalse(leaked(secret, out), out)
                    self.assertIn("[redacted]", out)

    def test_ordinary_words_are_left_alone(self):
        text = "the user is home and sensor.user_id_badge is on"
        for name, fn in REDACTORS:
            with self.subTest(redactor=name):
                self.assertEqual(fn(text), text)

    def test_a_named_credential_and_an_address_are_taken_out(self):
        for text, gone in NAMED:
            for name, fn in REDACTORS:
                with self.subTest(text=text[:40], redactor=name):
                    out = fn(text)
                    self.assertNotIn(gone, out)
                    self.assertEqual(fn(out), out, "a second pass changed it")

    def test_words_about_a_credential_are_left_alone(self):
        for text in ORDINARY:
            for name, fn in REDACTORS[:3]:
                with self.subTest(text=text, redactor=name):
                    self.assertEqual(fn(text), text)

    def test_a_json_dump_is_still_json(self):
        raw = {"password": 12345, "latitude": 40.71, "url": "http://u:p@h", "ok": True}
        out = json.loads(reports.redact(json.dumps(raw)))
        self.assertEqual(out, {"password": "[redacted]", "latitude": "[redacted]",
                               "url": "http://[redacted]@h", "ok": True})

    def test_a_captured_question_is_redacted_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(capture, "CAPTURE_DIR", Path(tmp)):
                path = capture.record("run-1", source="ask",
                                      question="why does password: hunter2 fail?",
                                      bundle={"mqtt_password": "abc", "latitude": 1.5})
            text = path.read_text(encoding="utf-8")
        for gone in ("hunter2", '"abc"', "1.5"):
            self.assertNotIn(gone, text)

    def test_a_token_field_in_json_is_blanked(self):
        raw = '{"access_token": "abcdefgh12345678", "value": "on"}'
        out = reports.redact(raw)
        self.assertNotIn("abcdefgh12345678", out)
        self.assertIn('"value": "on"', out)
        self.assertEqual(
            capture.redact({"refresh_token": "abcdefgh12345678", "value": "on"}),
            {"refresh_token": "[redacted]", "value": "on"})

    def test_a_captured_value_is_judged_by_the_name_beside_it(self):
        call = {"service": "lock.unlock", "port": 8123, "status_code": "4040",
                "error": {"code": 1006}, "history": [1, 2, 3, 4, 5],
                "data": {"entity_id": "lock.front", "code": "4821", "pin": 7788},
                "network_key": list(range(16)), "bindkey": "231d39c1d7cc1ab1" * 2}
        self.assertEqual(capture.redact(call), {
            **call, "network_key": "[redacted]", "bindkey": "[redacted]",
            "data": {"entity_id": "lock.front", "code": "[redacted]",
                     "pin": "[redacted]"}})

    def test_a_github_token_never_reaches_an_issue(self):
        for token in ("ghp_" + "a1B2" * 9, "github_pat_" + "a1B2_" * 6):
            self.assertNotIn(token, upstream.scrub(f"push failed with {token}"))


class TestTheHouseBook(unittest.TestCase):
    """The house book is handed to a sitter, or shared by a link nobody signs
    in to: no code and no password, however the sentence was written, and
    everything else a sitter needs."""

    def test_a_code_or_a_password_said_in_a_sentence_is_taken_out(self):
        import house_book
        for text, gone in (
                ("The code for the garage is 4821", "4821"),
                ("The alarm code we use is 4821", "4821"),
                ("Garage keypad: 4821", "4821"), ("The lockbox is 7788", "7788"),
                ("safe combination 12-34-56", "34"), ("4821 opens the gate", "4821"),
                ("The gate opens with 4821", "4821"),
                ("The Wi-Fi password is sunflower", "sunflower"),
                ("The password for the guest network is blue parrot seven", "parrot"),
                ("The Wi-Fi password: correct-horse-battery-9", "horse"),
                ("The guest wifi password is Welcome2OurHouse!", "Welcome"),
                ("The guest code changed from 4821 to 9911", "9911"),
                ("Enter 4821 then # on the keypad", "4821"),
                ("Garage door: 4821", "4821"), ("The code to the shed is A482", "A482"),
                ("The code is four eight two one", "eight"),
                ("Wi-Fi password - sunflower", "sunflower"),
                ("The WiFi key is sunflower42", "sunflower"),
                ("The back door unlocks using 4821", "4821"),
                ("Key box by the door, 4821", "4821"),
                ("rtsp://admin:Hunter2pass@192.168.1.4/stream", "Hunter2")):
            with self.subTest(text=text):
                out = house_book.redact_text(text)
                self.assertNotIn(gone, out)
                self.assertEqual(house_book.redact_text(out), out)

    def test_what_a_sitter_needs_stays(self):
        import house_book
        for text in ("The Wi-Fi password is on the fridge.",
                     "If the password is wrong, the lock is closed for 5 minutes",
                     "If the keypad beeps, call Ann at 800-555-1234",
                     "If the alarm code fails call Ann on (555) 234-5678.",
                     "The house is at 1420 Maple Street, vet: vet@example.com",
                     "The code for this automation waits 300 seconds",
                     "wake up code: 7 minutes", "The garage opens at 07:00",
                     "The keypad battery was changed in 2025",
                     "The dishwasher shows code E24 when the drain is blocked",
                     "The garage code was changed on 2026-05-12",
                     "Washer error code E18 means a blocked pump", "Our zip code is 78704",
                     "The garage opens with the 433 MHz remote",
                     "Use 1800 W at most on the porch socket"):
            with self.subTest(text=text):
                self.assertEqual(house_book.redact_text(text), text)

    def test_a_line_kept_from_before_is_held_to_the_rule(self):
        import house_book
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "book.json")
            Path(path).write_text(json.dumps({"book": {"sections": [
                {"key": "doors", "title": "Doors", "entries": [
                    {"text": "The code for the garage is 4821."},
                    {"text": "The garage has a keypad.", "sources": [
                        {"key": "fact:1", "label": "The code for the garage is 4821"}]},
                ]}]}}), encoding="utf-8")
            state = house_book.load(path)
            self.assertTrue(state["cleaned"])
            self.assertNotIn("4821", json.dumps(state))


class TestLikedCarriesCountsOnly(unittest.TestCase):
    """The Liked stream reads stores full of names and typed words, and
    files counts and brAIn's own names for its rules and kinds."""

    def test_no_name_no_typed_word_and_no_entity_leaves(self):
        from devloop import streams
        private = ("Marguerite", "person.marguerite", "sensor.nursery_door",
                   "the nursery door was left open", "because the baby sleeps",
                   "Welcome home, Marguerite", "Lock the nursery at night")
        signals = {
            "settled": [
                {"source": "check:battery_low", "kind": "fixed", "release": "9.9.9",
                 "text": "the nursery door was left open",
                 "note": "because the baby sleeps", "source_title": "Marguerite's rule"},
                {"source": "check:battery_low", "kind": "accepted"},
                # A producer keyed on an entity is counted under its family.
                {"source": "baseline:sensor.nursery_door", "kind": "fixed"},
                {"source": "baseline:sensor.nursery_door", "kind": "fixed"},
                # A source that is a sentence is not printed at all.
                {"source": "Marguerite", "kind": "fixed"},
                {"source": "Marguerite", "kind": "fixed"},
            ],
            "presence": {
                "people": {"person.marguerite": {"name": "Marguerite",
                                                  "retired": {"morning": 1}}},
                "touches": [{"id": "a1", "person": "person.marguerite",
                             "name": "Marguerite", "kind": "arrival",
                             "text": "Welcome home, Marguerite",
                             "reason": "because the baby sleeps",
                             "reaction": "thanks"}]},
            "proposals": [{"kind": "automation", "status": "accepted",
                           "title": "Lock the nursery at night",
                           "note": "because the baby sleeps"}],
            "fixes": [{"status": "held", "text": "the nursery door was left open"}],
            "morph": {"items": [{"status": "done", "title": "Marguerite"}],
                      "keeps": {"card:c1": {"entity": "sensor.nursery_door",
                                            "why": "because the baby sleeps"}}},
            "discussions": 2,
        }
        rows = streams.liked(signals, "9.9.9")
        self.assertEqual(len(rows), 1)
        sent = " ".join(str(rows[0].get(k) or "")
                        for k in ("where", "what", "detail", "body"))
        for secret in private:
            self.assertNotIn(secret.lower(), sent.lower())
        # And what it is for did arrive: the rule, the family, the counts.
        self.assertIn("| `check:battery_low` | 1 | 1 | 0 | 1 |", sent)
        self.assertIn("| `baseline` | 2 | 0 | 0 | 0 |", sent)
        self.assertIn("| `arrival` | 1 | 1 | 0 | 0 | 0 |", sent)

    def test_a_house_with_nothing_counted_files_nothing(self):
        from devloop import streams
        self.assertEqual(streams.liked({"settled": [], "presence": {}}, "9.9.9"), [])


class TestOrdinaryWordsSurviveAliasing(unittest.TestCase):
    """A household's one-word names are aliased where they are names, and
    the same word used as English is left in the report's prose."""

    def aliases(self):
        from devloop.aliases import Aliases
        a = Aliases()
        a.learn({
            "switch.screen": {"name": "Screen"},
            "light.inside": {"name": "Inside"},
            "binary_sensor.box": {"name": "Box"},
            "person.will": {"name": "Will"},
            "person.grace": {"name": "Grace"},
            "light.kitchen_ceiling": {"name": "Kitchen ceiling", "area": "Ben's room"},
        })
        return a

    def test_the_prose_comes_out_unchanged(self):
        a = self.aliases()
        text = ("On a phone the message box sits under the home indicator "
                "inside HA's frame; full-screen is off.")
        self.assertEqual(a.apply(text), text)
        self.assertEqual(upstream.compose(
            {"fp": "x", "where": "Ask", "what": "w", "body": text}, a)["body"].count(text), 1)

    def test_the_name_used_as_a_name_is_aliased(self):
        a = self.aliases()
        screen = a.names["switch:Screen"]
        for text in ("Screen is on", "the Screen switch", "the screen switch",
                     "`Screen`", "`screen`", '"screen"', "| switch.screen | screen | on |",
                     "screen", "- screen: off", "Ask · screen", "screen (switch.screen)"):
            with self.subTest(text=text):
                out = a.apply(text)
                self.assertIn(screen, out)
                self.assertNotRegex(out.casefold().replace(screen.casefold(), ""),
                                    r"(?<![\w.])screen\b")
        self.assertEqual(a.apply("Box: open"), a.names["binary_sensor:Box"] + ": open")

    def test_a_persons_name_is_aliased_however_it_is_written(self):
        # "will grace the hall" loses its verb: a sentence a reader has to
        # reread costs less than a name that leaves the house.
        a = self.aliases()
        will, grace = a.names["person:Will"], a.names["person:Grace"]
        self.assertEqual(a.apply("Grace said the lights were off"),
                         f"{grace} said the lights were off")
        self.assertEqual(a.apply("will grace the hall"), f"{will} {grace} the hall")

    def test_a_name_inside_an_id_is_aliased_and_code_is_not(self):
        from devloop.aliases import Aliases
        a = Aliases()
        a.learn({"person.zoe": {"name": "Zoë Page"}, "person.will": {"name": "Will"},
                 "light.wills_room": {"name": "Will's room"},
                 "light.bens_room_lamp": {"name": "Ben's room lamp"}})
        for text in ("id: bens_room_lamp", "event esphome.zoes_button_pressed", "zoe_steps",
                     "the Ben\u2019s room lamp is off", "Bens room", "ZoëPage", "wills_room"):
            with self.subTest(text=text):
                self.assertNotRegex(a.apply(text), r"(?i)zo[eë]|\bbens?|wills?_")
        code = "grace_period = last_will_topic; page_size=10; brain_status.py, kitchen_lights"
        self.assertEqual(a.apply(code), code)

    def test_a_name_off_the_word_list_is_aliased_in_lower_case(self):
        from devloop.aliases import Aliases
        a = Aliases()
        a.learn({"light.dexter": {"name": "Dexter", "area": "Nursery"},
                 "switch.desk": {"name": "Desk", "area": "Office"},
                 "light.kitchen_light": {"name": "свет"},
                 "switch.screen": {"name": "Screen"}})
        for text, real, alias in (
                ("dexter's lamp is stuck", "dexter", a.names["light:Dexter"]),
                ("the nursery is warm", "nursery", a.names["room:Nursery"]),
                ("office door", "office", a.names["room:Office"]),
                ("свет на кухне", "свет", a.names["light:свет"])):
            with self.subTest(text=text):
                out = a.apply(text)
                self.assertNotIn(real, out.casefold())
                self.assertIn(alias, out)
        self.assertEqual(a.apply("then the screen goes blank"),
                         "then the screen goes blank")

    def test_a_trackers_or_a_zones_name_teaches_only_what_names_somebody(self):
        # A router makes a tracker of every client: the words of "The Print
        # Server" are not people, and the owner of "Emma phone" is.
        from devloop.aliases import Aliases
        a = Aliases({"names": {"person:The": "Person 7", "person:Home": "Person 1",
                               "person:Page": "Person 2"}})
        a.learn({
            "zone.home": {"name": "Home"},
            "zone.grandma": {"name": "Grandma's house"},
            "person.will": {"name": "Will Page"},
            "device_tracker.voice": {"name": "Home Assistant Voice"},
            "device_tracker.ap": {"name": "Upstairs Access Point"},
            "device_tracker.server": {"name": "The Print Server"},
            "device_tracker.emma": {"name": "Emma phone"},
            "device_tracker.brian": {"name": "Brian's iPhone"},
        })
        text = ("Home Assistant did not answer; panel server.py line 12, no "
                "access to the voice pool at this point in the house")
        self.assertEqual(a.apply(text), text)
        for name in ("Emma", "Brian", "Grandma", "Will", "Page"):
            with self.subTest(name=name):
                self.assertNotIn(name.lower(), a.apply(f"{name} said it, {name.lower()}").lower())

    def test_a_persons_typed_words_and_a_log_keep_the_strict_rule(self):
        a = self.aliases()
        screen = a.names["switch:Screen"]
        self.assertEqual(a.apply("the screen goes blank", strict=True),
                         f"the {screen} goes blank")
        self.assertIn(screen, a.apply("The owner said:\n\n> the screen goes blank"))
        self.assertIn(screen, a.apply("log:\n```\nERROR the screen died\n```"))
        entry = {"fp": "x", "stream": "look", "where": "Fix: blank",
                 "what": "the screen goes blank",
                 "owner_words": "the screen goes blank when I open Ask",
                 "log_excerpt": "ERROR: timeout reading the box"}
        body = upstream.compose(entry, a)
        self.assertNotIn("screen", body["title"].casefold().replace(screen.casefold(), ""))
        block = body["body"].rsplit("```json brain-devloop", 1)[1]
        self.assertNotRegex(block.casefold().replace(screen.casefold(), ""),
                            r"\bscreen\b")
        self.assertNotRegex(block, r"\bbox\b")

    def test_a_distinctive_name_is_aliased_in_prose(self):
        a = self.aliases()
        out = a.apply("the kitchen ceiling flickers in ben's room every night")
        self.assertNotIn("kitchen ceiling", out.casefold())
        self.assertNotIn("ben's room", out.casefold())
        self.assertIn(a.names["light:Kitchen ceiling"], out)
        self.assertIn(a.names["room:Ben's room"], out)


class EsphomeSecretsTest(unittest.TestCase):
    """A device's checked config comes back with every `!secret` resolved."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        (self.dir / "secrets.yaml").write_text(
            "wifi_ssid: OurHouse\nwifi_password: hunter2222\n"
            "mqtt_user: porch-user\n")
        journal_dir = self.dir / "edits"
        for p in (patch.object(esphome, "ESPHOME_DIR", self.dir),
                  patch.object(automation_writer, "JOURNAL_DIR", journal_dir),
                  patch.object(automation_writer, "SNAP_DIR",
                               journal_dir / "snapshots"),
                  patch.object(automation_writer, "INDEX",
                               journal_dir / "index.jsonl")):
            p.start()
            self.addCleanup(p.stop)

    def test_a_validated_config_shows_no_secret(self):
        job = esphome.Job("validate", "porch.yaml", "addon")
        job.add("wifi:\n  networks:\n    - ssid: OurHouse\n"
                "      password: hunter2222\napi:\n  encryption:\n"
                "    key: 'AbCd1234='\nmqtt:\n  username: porch-user\n"
                "  port: 1883\nINFO Configuration is valid!")
        text = "\n".join(job.as_dict()["lines"])
        for secret in ("OurHouse", "hunter2222", "AbCd1234", "porch-user"):
            self.assertNotIn(secret, text)
        self.assertIn("port: 1883", text)
        self.assertIn("Configuration is valid!", text)

    def test_the_secrets_file_is_not_copied_read_or_replaced(self):
        self.assertTrue(esphome.set_secret("wifi_password", "new-one-1")["ok"])
        self.assertFalse((self.dir / "edits").exists())
        self.assertFalse(esphome.read_config("secrets.yaml")["ok"])
        self.assertFalse(esphome.write_config("secrets.yaml", "a: b\n")["ok"])
        self.assertIn("OurHouse", (self.dir / "secrets.yaml").read_text())


if __name__ == "__main__":
    unittest.main()
