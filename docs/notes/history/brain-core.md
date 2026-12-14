# brAIn: rules for any change: history moved out of docs/notes/brain-core.md

What each rule in `docs/notes/brain-core.md` cost to learn. None of it is needed to follow the rules; it is here for the next person who wonders why the option translations, the guards, the access logs, the atomic writes, brAIn's one name and voice, the prose cuts and the module hygiene work the way they do. Pointers to tests under `tests/` name files that were removed in November 2026 with the old suite; the rules they enforced still hold.

## Options and switches

- **Every option needs a line in `translations/en.yaml`, or the UI shows the raw key.** `test_addon_hardening` failed on an option with no entry, an entry with no option, and an entry missing a name or description.
- The `enable_insights` gate shipped exported and unread for two releases, switching a face off in the docs and nowhere else.

## Guards

- **A guard that refuses has to change the next attempt, or it is a loop.** The size check rejected an over-cap document and returned, so the daemon re-ran the identical prompt every 5 minutes and got the identical answer while the queue grew.
- **A pass writes TWO capped files and from 1.18.0 until 1.52.1 only one of them was retried** — an over-long `voice.md` returned on its first overshoot with no note fed back and no attempt spent, which was this rule's own bug left standing in the sibling branch six lines below the fix, and worse in one way: that failure named no remedy anybody could perform and the queue could not drain by any route.
- In the insight bundle, memory and the house context used to split 4 KB with memory first, which truncated any real document mid-fact *and* starved the house context whenever memory filled it.
- **A guard keyed on an option that does not exist is a guard that is off, silently.** The table asked after `enable_assist` and `enable_automations`; the add-on has never had those options. Both entries were skipped on every real install: **the automation listener dying was reported by nothing**, and `_assist_daemon` returned on its first line and could never fire. Nothing errored; two guards were simply never asked. `enable_terminal` and `learning` were right, which is exactly what made the other two invisible. The suite could not see it because the fixture wrote the same names down that the code did (the `_error_code` envelope failure again), so `tests/test_health.py` read every name out of `config.yaml`'s own schema and **drives `_assist_daemon` over every option in it** to prove at least one switches it on.

## Logs, bridges and writes

- **And when a bridge does drop, it has to say why.** The cancelled loser was still inside `dst.send_*` when the `async with` closed the upstream socket under it, and a bridge that broke mid-frame was indistinguishable from a browser closing politely. A first cut of `_settle` that awaited each loser under `suppress(CancelledError)` reported the loser's incidental `ConnectionResetError` while the winner's reason went unread and unretrieved: the same bug one case narrower.
- **`tmp + rename` is atomic against a reader and a race against a writer, and every store had the second one.** In the voice area map, two refreshes at once shared one `.tmp` and the second raised `FileNotFoundError`. In the panel it surfaced as `test_fix_and_snooze_offer_no_undo` failing about one full-suite run in three, which read as CI flakiness for as long as nobody traced it. `test_atomic_write.py` reproduced the old recipe failing before asserting the new one did not (a guard measured against a demonstrated failure rather than a described one), plus a grep-level test so a new store could not copy the pattern back in. The old prune quietly took `/data/run-sources.jsonl` away from the `claude` user that `run.sh` had created it for.
- **Who ran a conversation is a contract, not a guess.** The silent failure of the shared `/data/run-sources.jsonl` write is how its ownership went unnoticed.

## brAIn's name and voice

- **brAIn speaks as "brAIn", and its parts have no names a person reads** (`tests/test_one_voice.py`). Cards said "I", findings said "brAIn" and "it", and a fault row quoted "what the Resident last said": four narrators for one assistant.
- **One name in stored words too** (#1267).
- **Who brAIn is has ONE stored answer, and a model's prose about brAIn reads it** (`tests/test_one_identity.py`). A house's findings said "My spoken voice changed from A to B", another that the household chose C, a card that B was already the voice, and one told the owner to edit "line 27 of chat_identity.md" and call `note_personality_change`. A looser `voice_named` pattern stored "children" from "Keep a calm voice when talking to children."
- **A settled voice asks to update brAIn's own files in the same step** (#769, `tests/test_voice_decision_instructions.py`). The household chose a voice, the store took it, and an override of chat_identity.md and the persona went on naming the old one until a finding complained with nothing to press. The review's probes "Use the Assistant voice pipeline" and "Voice: Dutch accent please" would have had their own words rewritten by a rule that took any capitalised word beside "voice".
- **A voice the household chose, found in memory, is the same press** (1534). The choice was recorded as a memory fact while the stored voice stayed the old one.

## Prose

- **Prose is never stored ending mid-word** (`tests/test_finding_prose_clipped.py`).
- **A card field is cut by whole sentence or whole list item, never mid-clause** (`tests/test_prose_cut_whole.py`, #560). `test_text_on_screen` pinned `clip`'s "should.…".
- **The household is "you", and developer strings are Details** (#562, #563). `test_open_row_look_reason` kept file names in a look's reason.
- **One temperature formatter and one short date, both the house's** (#1332). **And one clock** (1589): "open since 18:46" was cut to "since 18" by a title's subject colon.

## The server

- **A test that patches a module patches the one the server holds.** `tests/test_card_opportunities.py` failed five ways in a full run and passed alone for exactly this reason.
- **In a fifteen-thousand-line module a second `def` of the same name is a silent replacement, so grep before you name a helper.** W2C added `_today` and `_house_snapshot` to `server.py`. Both names were already taken, by `/api/status`'s date and by the insight bundle's house block. Python kept the later definition, so `/api/status` and three insight tests broke far from the change that broke them. They are `_house_date` and `_registry_snapshot` now. This bullet was folded into the later one below in the December 2026 consolidation.
- **Two module-level defs under one name are one function, the second, for every caller** (1541, 1542, 1592). `server.py` had `_shares_subject(card, covers)` for the other-cards block and, fifteen thousand lines on, `_shares_subject(eid, subjects)` for a Resident record; the second replaced the first everywhere, so every card run beside another card asked `card in covers` and ended "unhashable type: 'dict'", read on the house as Claude's last words. `findings_store._words` had the same shape at the time (its second def, for `turned_down`, was what the first's callers got); it has one def now.
- **A local that shadows a parameter is a feature that does nothing, silently** (`ha_data.collect_orientation`'s `counts`). Every test of the new `domains` parameter passed because they asserted it was *accepted*; `tests/test_card_refresh.py` drove the real `collect_orientation` over faked Core reads and asserted what reached `_read_context`.
- **`/api/status` reads off the loop.** It parsed every stored card on the event loop to read one date.
- **And it answers from memory** (#1684): on a large house every first paint waited on the read. **The panel's own files go out gzipped to a client that takes it** (#1684).
