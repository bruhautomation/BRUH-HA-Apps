# brAIn: upkeep jobs: history moved out of docs/notes/maintenance.md

What each rule in `docs/notes/maintenance.md` cost to learn. None of it is needed to follow the rules; it is here for the next person who wonders why Tidy, upgrade advice, the overnight check, the house book, the access checks or the maintainer work the way they do. Pointers to tests under `tests/` name files that were removed in November 2026 with the old suite; the rules they enforced still hold.

## Tidy

- **"No, do this instead" is a row changed in place.** The card's ticks were once a set kept from the last table, which ticked ids that named different rows and left Apply greyed out; that is why they are keyed on the proposal (`todayState.tickedKey`).

## Upgrade advice

- **It reads the device before it answers** (#663). A Z-Wave switch's firmware notes changed one parameter's default; the run held no tools, the facts sat in the node's configuration parameters, a correct answer resting on one was demoted because it was not a line of YAML, and the model guessed a parameter name. The run became `run_analyst` scoped to `ADVISOR_TOOLS`.
- **The reason is stored whole.** A 500-character cut was made here mid-word and was the only copy (#660).
- **Installing is a person's press on a checked safe verdict, and nothing else installs.** The AST test in `test_upgrades.py` held that the module never calls `update.install`, and `tests/test_upgrade_advisor_reads.py` read off the server's AST that the one function naming the install service is the route's own, reached from nothing a loop calls.
- **An update card opens by its id.** `GET /api/case/{id}` answered 404 for every id, and `/api/cases` listed no cases while its `open` counted Today's own two cards.

## The overnight check

- **A transient is not a cause, and a reload is brAIn's.** The rules came from a house's override of `sre.SYSTEM`, generalised.
- **A finding's "what to do" is what brAIn read, or nothing** (`tests/test_fix_from_evidence.py`). A Music Assistant connection error with one player failing was told "Restart the router or DNS server", an integration error "check that integration's settings, or report it to its author", a plug finding "check that it is switched on" about a plug brAIn reads, and "Stop the pump now" stood on one reading. The per-category sentences (`_record_fix`, `_not_your_template_fix`, `_error_fix`, `_source_fix`, the flood check's "read the log, reload it", the dehumidifier's "check it is switched on") were deleted.
- **A log line resolves only to its own integration's things** (#434). "LIFX is logging the same error" was filed on an unrelated motion sensor whose name was in the message, and an automation's error on whichever automation sorted first. `test_network_checks` pinned the tracker case of `integ.log_flood`'s `_device_named`.
- **A log-only cause says what failed** (#444).
- **What a log finding says, and who it is filed on.** Filing a line that named nothing of the integration's on the integration's first entity filed a blind's errors on a sibling cover.
- **A passing error is held, not filed** (`tests/test_sre_transient.py`). The pass filed "needs you" problems for bursts round a restart (a cloud reconnect, a Bluetooth drop, a Cast retry, an add-on coming back) while everything the integration provides was working when the card was read, and its fix told the owner to reload the integration.
- **A media player that sleeps when switched off is held too** (`tests/test_sre_explained.py`, #612). A TV that left the network whenever it was turned off was filed as "unreachable for Google Cast for hours" off the integration's error counts.
- **A load failure is re-checked before it is filed** (`tests/test_sre_load_error_rechecked.py`, #723). One "Invalid config … at templates.yaml, line 27" line became a serious "cannot load because of a typo" while the sensor it named reported a state.
- **An explained automation error stays explained** (`tests/test_sre_explained.py`, #578). An automation filed as failing at a step, answered Wrong with why ("it switches the bulb and leaves the lamp powered so it keeps routing"), came back the next night in new words.
- **An explained failure to reach a device that is down holds however the error is worded** (#1260).

## The house book

- **It is a pane of its own** (#1466 put Add info and Add to this section on one line).
- **Citations.** Redaction ran over-eager at first and ate entity ids and "the code the house uses", which is why `_TOKENISH` refuses underscores and `_CODE_NEAR` needs a digit.
- **A question the registry already answers is not asked.** Matching areas by name rather than id is how a sensor placed through its device was asked where it was.
- **One lookup, `registry_answers`, and it reads the words too** (#561, `tests/test_question_registry_answers.py`). "Where is <a motion sensor>?" came in under an automation subject and "How is the alarm disarmed?" was passive, so neither was caught. The list of shapes it reads was widened in #1206.
- **A gap reads as a question everywhere** (#502, `tests/test_house_book_self_answer.py`).
- **A question the lookup answers is written into the book, not dropped** (#773, `tests/test_house_book_looks_up_first.py`). The answer went nowhere, and nothing read a button's mapping; `placed` became `{entity: area_id}` for it.
- **And the facts the house holds answer it too** (#697).
- **An open question is looked up again, and one the house answers now is written in and set aside** (#1409). The lookup ran once, when the question was written, so a room assigned, an automation written or a fact learned afterwards left "Where is <a sensor>?" on the list with the first look's "the sensor is already assigned to an area" under it. The `nobody_has_touched` refusal in `look_may_set_aside` was added then.
- **A question says what brAIn looked up first, scripts are looked up too, and a subject's room answers only where the subject is** (#1310). 5.5.2's lookup read rooms and automations and dropped what it answered, but a question that was still asked said nothing of the search, so it read as asked before looking. Its detail then ended with a narration of that search, "brAIn looked in Home Assistant first: …"; 1586 removed it, because it made a question read as a fault report.

## The access checks

- **Posture is read live.** The collector test mocked `terminal_sessions` rather than reading the real `/proc`, which a test running beside it could own.

## The maintainer

- **The page.** `tests/manual/measure-upkeep.mjs` was verified against a deliberate regression first (six failures) and ran in CI's `layout` job until the suite was removed.
