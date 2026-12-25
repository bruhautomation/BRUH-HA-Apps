# brAIn: Today, the cards and their buttons

Today's layout, cases as a read-model, answers/situations and the button row, who-acts lines, To Do and History, Morph's bridge (feed.json, cases.json, replies).

Part of the project notes (see `CLAUDE.md` › *Where the notes are*). Read this file before changing what it covers; add a rule here, in two or three sentences, not in `CLAUDE.md`. A rule that ends in […] has more behind it: search for its first words in `docs/notes/detail/today-cards.md` before changing what it holds.

What each rule cost to learn is in `docs/notes/history/today-cards.md`. The `measure-*` scripts named here are the hand tools in `tests/manual/`, not gates.

## The screen

- **Today is the one screen for deciding, and it carries only what a decision needs** (`index.html`'s `#viewFindings`, `renderFindings` / `renderTodayChrome` / `renderTodaySetup`, `panel/today.py`, `/api/today`, `/api/history`, `docs/design/ui-redesign-2026-10.md`). […]
- **Today renders the cases and still renders what no case covers** (`renderFindings` / `todayCards` / `makeCase`). The pane keeps `data-view="findings"`, `#viewFindings`, `#findList` and `#findBadge`, so every handler and deep link still binds, and `switchView("todo" | "proposals" | "upkeep")` lands on it. […]
- **Updates brAIn has nothing to say about are one entry** (#2078; `server._routine_update` / `_queued`, `routine` on `/api/today`'s updates, `makeUpdatesFold`). An update whose check could not tell (`verdict: unknown`, which is also every answer that did not quote what it read) is not a card each: four "This needs you" cards saying brAIn could not tell were most of the badge. One on its own is not folded: it is the plain update card, reason on its face. […]
- **A suggestion is a card in Today's queue, drawn from the proposals store** (`makeSuggestion`, `cases.FEED_STORES`). […]
- **The sentence names what the number counts, and they are one computation** (`needsSummary`, `syncNeedsCount`, `needsCountNow`). […]
- **The feed sorts by band, then by `created_at` in seconds whatever the store** (`cases._BAND` / `_band`). Questions have a band of their own, just under the high-stakes problems.
  - A question is the one case only the person can answer. Under every warning it is never answered.
- **Every case and finding row carries how soon to act, from what is at stake** (`answers.act_tier` / `ACT_TIERS` / `ACT_WORDS`, `server._act_of`, `act` on `_cases_payload` and `_findings_payload` rows, `actWords` / `ACT_RANK` in `app.js`). […]
- **A security or safety finding is a Problem whatever its severity** (`answers.chip`): `sec.*` checks file at `info`, and any other `info` row is a Tidy-up. An Urgent card carries a band down its left edge as well as the word.
- **Text cut by the card's clamp has a "More"** (`qMoreRefresh`): it is the card's own Details, whose summary reads "More" (accent, body size, 44px at phone width whatever the pointer) when the body is cut, and opening it releases the clamp and opens the card in place, so the cause and the step are never readable only through Details. Open survives a repaint by case id. […]

## The card's words

- **The fix block's heading is one word, and the press under it says whose fix it is** (`app.js`'s `qFix` / `cases._base`'s `fixable`). Today's card says **Fix** over two lines, and who does it is the primary press under it — **Go ahead** where brAIn could act, **Add to To Do** where hands are needed — so the heading cannot disagree with the button, and the who-acts line over both (next bullet) says it in words. […]
- **Every card on Needs you says who acts, in one line, and the line is read off its primary press** (`answers.who_acts` / `WHO_OF_VERB` / `who_line`, `server._who_for`, `qWho` in `app.js`). […]
- **The step a card shows is the household's to do** (`findings_store.shown_fix` through `house_words.household_step` / `developer_sentence`, read by the list and `cases`). […]
- **A card is read by name, and the names come off the last checks pass** (`server._NAMES` / `_note_registry` / `_entity_names_in`, `names` on the feed payload, `prettyText` in `app.js`). […]
- **And a model-written row is STORED in those words** (`panel/house_words.py`, `findings_store.plain` / `_plain_row` / `DISPLAY_NAMES` / `HOUSE_TZ`): `add_case`, `add_many` (a source with no colon), `refine` and `set_fix` put an id the names map knows as its name, a UTC time in the house's zone and the add-on's Supervisor slug as "brAIn" before the row is written — `text` only where it is the model's own claim (never a check's, never `SUBJECT_FOLD_EXCLUDED`'s), evidence never, and the correction, safety and security sources not at all. […]
- **A placeholder is refused at the same door** (`house_words.placeholder`, `findings_store.PLACEHOLDER_REFUSED`, `resident._no_placeholder`): `templates` turns template code into the words "a template", which is prose in a detail and a hole in a step; a detail, fix or To Do sentence holding a quoted or assigned "a template", `<entity>`, `YOUR_…`, TODO, xxx or an ellipsis standing for a value is dropped by `_plain_row` (so `refine` keeps the sentence it had), refused by `set_fix`, and dropped by `parse_case`, and the investigation's contract says a fix names real values.
- **A step that hands the choice back is refused at the same doors** (`house_words.fork`, `findings_store.FORK_REFUSED`, `resident._one_step`, `prompt_kit.ONE_STEP`). A `fix` or To Do sentence holding "either … or", "if not, …", "also confirm/check", "check whether", "if asked/needed" or "whichever" is dropped by `_plain_row` and `parse_case` and refused by `set_fix`; `detail` may still weigh two causes. […]

## The answer row

- **A card's buttons are decided from the case, once, and every surface renders that list** (`panel/answers.py` — `situation` / `answers` / `more` / `request_answers`; `cases.answers`, the mirror's `answers`, `repairs.FindingRepairFlow.menu`, `notify_router.actions_for`). […]
- **One row of answers on every problem, and the situation decides the reason rather than the buttons** (`answers.HANDS` / `PREFILL` / `MAX_VISIBLE`). […]
- **A card shows one answer, at most two plainly different ways to decline or put it off, and the ⋯ for the rest, in the same words at every width** (`splitAnswers` / `POSTPONE_VERBS` / `DECLINE_VERBS` / `MENU_RANK`, `caseOverflow` in `app.js`; #2365). […]
- **The row is the same on every card, including the ones no case covers** (`makeLooseFinding`, `answers.plan_refused`). A live finding the case list does not cover (one still waiting for a first look, or every row when the list could not be built) is drawn as the same card with **Add to To Do · Snooze · Ignore** and **Unchecked** on its meta line, never its own row of six. […]
- **A fix brAIn already applied reads as fixed, not as a problem with a reply line** (`makeCase`'s `applied`: the case's `situation` is `change`, the server's `answers.situation`; never `kind: "change"` alone, which an informational note also carries and reads `acknowledge`). Its title is "Fixed: …" (unless the claim already opens with Fixed), its row is the server's Done (primary) and Undo with Ask behind the ⋯, and it has no Respond (a thread already said stays drawn): Respond beside Undo under a problem's title reads as a problem still open.
- **Every finding card has a Respond line, and it is Morph's reply line in the panel** (`server.h_case_respond` / `_panel_respond` / `_UNDO_SINK`, `interpret`'s `panel` surface, `addRespond` in `app.js`). […]
- **Ignore on a Resident report offers short reasons as chips, and a chip is only words** (`answers.reason_chips` / `REASON_CHIPS` / `CHIP_NEVER_WORDS`, `chips` on the `wrong` press in `_cases_payload`, `reason_chips` on `_findings_payload`'s rows, `openNoteForm`'s `opts.chips`, `.findnotechip`, `measure-today`). The Resident has no rule to mute. […]
- **A snooze from Home Assistant that names no length is the feed's Snooze** (`finding_requests.parse` → `hours: None` → `server._request_snooze_until` → `cases.snooze_until`). A phone's snooze names no hours and gets the feed's stakes-based length (`SNOOZE_BY_STAKES`), so one word means one length. Repairs' "Remind me tomorrow" names its 24 hours on the button and sends them, so it keeps them.
- **A lock's door sensor that disagrees with the contact sensor is answered on the card before the lock's app** (`evening.door_disagree`'s `ROLE_LOCK` / `ROLE_CONTACT` / `_disagree_detail`, situation `door_sensors` in `answers`). […]
- **A press on a card whose case has gone answers a typed 404, and the card leaves** (`server._gone` / `GONE_WORDS`, `_finding_or_404`, `h_case_verb` / `h_case_respond` / `h_case_get`, a hook's `{"gone": True}`; `app.js`'s `goneAnswer` / `cardGone` in `api()`). A card is drawn from the page's last read, and its case can end elsewhere meanwhile (a chat, a phone, another tab). […]

## Questions

- **Every question card has Dismiss, and it records nothing and teaches nothing** (`answers._dismiss_question`, `findings._dismiss`, verb `not_applicable` on `/api/case/<id>/not_applicable`, `findings_store.SETTLE_KINDS`, `hypotheses.not_applicable`). […] The one card it only puts off is Morph's repair of a dashboard card (`dismiss_waits`): a broken card is a fault, so `_end_morph_case` keeps no key, and Morph asks again after a week if it is still broken.
- **A question brAIn asks is a question** (`findings_store.as_asked` / `asked_question`, `answers.answers`' `gap` branch for an `asked` row, `server.h_question_answer`, `todayGroup`'s `questions` rule, `ha_mcp_server.get_findings`). […]
  - It is answered in words everywhere: a phone and Repairs offer no Yes or No on it (`answers._request_case` carries `asked`), a bare "No" is the whole answer and is filed as one (`_end_finding`), and the answers it offers to press (`answer_options`) are each sent as they read.
- **A question whose step is a person's errand is answered with Done, and Yes/No only answers a yes/no question** (`answers.asks_for_hands`, situation `person_check`, `resident.CASE_SCHEMA`'s `answer_with`). […]
- **An answered question leads with nothing, and the reply is read above the presses** (`answers.replied` — the thread's last turn is brAIn's after one of theirs, read off who said it — `answers.answers`' replied branch, `answers.more`, `who_acts`; `addRespond` puts the thread before `.card-actions`). After a reply that did not settle it, Yes is no longer primary, the row is Yes · No · Respond with Snooze and Dismiss behind the ⋯, and the who-line says "brAIn replied. Yes or No still settles it." A thread on any card sits above its buttons.
- **A house-book question is shown, never counted, and reads as a question** (`isBookRow` / `bookQuestionWords` / `todayCards` in `app.js`, `cases._shown_only`, `findings_store.open_count` / `waiting_look`). Decided by the row's `source` (`house_book`): no "House book:" lead on the title, no "looked in Home Assistant first" narration, one why sentence, and it is left out of the badge, the tally line, `queue_count` and `open_count`. It stays in Questions for you, behind the problems, because households answer these.
- **A notice that asks nothing is a Tidy-up and is counted nowhere** (situation `acknowledge`: `answers.group` / `chip` / `act_tier`, `cases._shown_only`, the panel's `shownOnly`). A row marked `informational` says "Nothing to do" on its face, so it is no problem and nothing waits on it; `kind: "change"` alone no longer makes a row a problem, only a change brAIn applied (situation `change`, with its Undo) does. The two halves of "shown, never counted" are those two functions, and a kind of row added to one goes into the other, or the page and the Home Assistant sensors give two numbers.

## Cases: the read-model

- **Cases are a READ-MODEL over the four stores, and an ending fires exactly one existing ending** (`panel/cases.py` / `CASE_HOOKS` / `h_case_verb`). […]

## To Do

- **To Do is a section of Today, and it has no badge.** A chore is not in the queue and not in the count (`cases.FEED_KINDS`), and Today is the queue with To Do under it, so the work you agreed to is on the screen you open without a second badge competing with the one that means *waiting on you*. The heading carries the count (`#todoCount`). Finished chores are History › Done with **Restore**. […]
- **A row is ticked, opened and talked to in place** (`todoUi`, `makeTodo` / `todoStory` / `tickTodo` / `tellTodo` in app.js). […]
- **A To Do card is one headline naming the device and the job, one line under it, and nothing said twice — and words that are not composed from parts are shown as written, never rewritten** (`findings_store.todo_parts` / `todo_item_parts` / `_headline` / `_line` / `_steps`, `checks.network.todo_words` / `todo_words_stored`, `checks._batteries._battery_todo`, `todo_store.WORDS`, the integration's `todo.item_for_todo`, `makeTodo`). […]
- **The list keeps itself current, and never touches a person's own item** (`todo_store.upkeep` on the scheduler tick, `chore_clear` after a checks pass, `add`'s merge, `keys_of`, `unmerge`; `findings_store._device_name` / `_renamed`). […]
- **Why #974 did not hold, and the headline is the job** (#2080; `todo_store.DATED_SOURCES`, `upkeep`, `findings_store._parts`). The near-freezing night is `check:climate.frost_ahead`'s row (`checks.thermal.FROST_CHECK`); `DATED_SOURCES` named only `climate.freeze`, which files no dated row, so a frost chore moved before items kept their date never lapsed. Both are listed now. […]

## History and Changes brAIn made

- **History says when and what was said on every row, and folds a kind that comes in numbers** (`today.FOLDS` / `_folded`, `makeHistoryFold`). […]
- **History says each answer in the words the household was shown, and its chips say who decided** (`findings_store._settled_headline` / `settled_title`, `today.history`'s `group`, `FILTER_LABELS`, `renderHistory`). […]
- **History › Changes brAIn made lists every change, newest first, each with its own Undo or the reason it has none, and never a second undo mechanism** (`panel/changes.py`, `GET /api/changes`, `POST /api/changes/edit|call/{ts}/undo`, `histFilters`/`changeMeta` in `app.js`). A call that failed says so, a visit to Minecraft is one row (`game_rows`), and the first page reaches down to the newest change that can be undone. […]

## Morph's bridge

- **Morph is brAIn's face, and the wire is files** (`panel/morph_bridge.py`, `server._morph_loop`, docs/design/morph-vision.md §13–14). […]
- **A finding is a conversation, and the words decide the ending** (`server._morph_reply` / `interpret`'s `morph` surface / `findings_store.append_thread`). […]
- **Morph's suggestions are a producer, and their answer goes back to Morph rather than into memory** (`_apply_morph_case` / `_end_morph_case` / `morph_bridge.note_ended`). An Undo that puts such a card back tells Morph too (`undo._tell_morph`, `learning._undone`): Morph acts on an ending within the minute, and without it the next Yes or No reaches a suggestion it has closed. […]
- **A conversation task is brAIn's chat by task** (`automation-listener.sh`, `kind: conversation`). […]
