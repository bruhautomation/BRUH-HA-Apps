# brAIn: notifications, Repairs and HA-side answers

Tiers and escalation, quiet hours, the dispatcher, the delivery ledger, swipe learning, speak first, requests from HA (To-do, Repairs, phone buttons, Reply), the findings mirror and watcher.

Part of the project notes (see `CLAUDE.md` › *Where the notes are*). Read this file before changing what it covers; add a rule here, in two or three sentences, not in `CLAUDE.md`. A rule that ends in […] has more behind it: search for its first words in `docs/notes/detail/notifications.md` before changing what it holds.

## The router, tiers and escalation

- **A notifier that wakes the house is a notifier that gets deleted, and severity is the wrong axis for it** (`panel/notify_router.py`). Every caller that announces new findings goes through the router, never straight to a notify service, because a policy that is only a service name and a severity floor lights a bedroom at night about something still true at breakfast. […]
- **A notification that cannot be answered twice is one people learn to ignore, and one that arrives for everything is one people delete** (`notify_router.tier_of` / `ESCALATION_S` / `server._escalation_tick`). […]
- **What may ring a phone is a few presses on ⚙ › Notifications** (`settings_store.NOTIFY_LEVELS`, `notify_level`, read by `server._findings_notify_target` over the add-on option): Urgent only, Serious problems too, Smaller problems too, Everything — one per severity. Unset (`""`, the default) the add-on option decides, so an install that never presses one is unchanged; "Use the add-on's setting" sets it back. The sentence box stays, as an optional refinement under the level, and the rule is said in words above it (`notifyRuleWords`).
- **The notify tier is a judgement and the escalate tier is not, and the dispatcher only ever sees the first** (`panel/dispatch.py` / `server._dispatch_notify_tier`). […]
- **What was held for the morning leaves inside the brief, and a held message on its own names what is wrong** (#2045; `brief.folds_held` / `FOLD_LEAD_MIN`, `server._brief_takes_held`, `notify_router.due_rows` / `drop` / `held_title`). […]
- **A subject a phone heard about this week is not pushed again unchanged** (`notify_router.said_before`, `server._not_said_before`, decision kind `said_before`). A finding is a new row each time its producer files it, so the store's dedupe cannot see the same subject told on Tuesday and filed again on Thursday; the delivery ledger does. […]

- **A message leaves the queue, and a rung is used up, when it was sent and not when it was tried** (`server._flush_held_findings`, `notify_router.record_failed` / `retry_wait`, `_send_notification`'s three answers). […]

## The delivery ledger and what it learns

- **Every message is a line in a ledger, and the tag is the thread back to it** (`panel/deliveries.py`). […]
- **A pattern in what somebody swipes is a question, never a setting** (`panel/notify_learn.py` / `server._notify_learn_pass` / `_end_notify_suggestion`). […]

## Other senders

- **BRUH Browser's "Yes, I'm here" button passes a person's tap on, and nothing else can** (`server.h_sibling_browser_help`, `_browser_human_remember` / `_browser_human_on_bus` / `_browser_human_tap`, `sibling_login.human_code` / `human_action` / `parse_human_action`). […]
- **A notify target that keeps failing is said somewhere that does not need it, with what did not arrive, and the next good send takes it all back** (`deliveries.failing`, `server._push_failing_sync` / `_push_failing_after_send` / `_target_name`, `notify_router.PUSH_FAILING_SOURCE`, `#todayPushBanner`). […]
- **A presence touch is a message for one person, so it only goes where only that person is** (`server._presence_channel` / `_presence_deliver`, `presence.buttons`/`parse_action`, deliveries kind `presence`). […]
- **Speak first is announce-only, and the refusals are the feature** (`panel/household.py` / `server._speak_first`, `speak_first` off by default). A serious, `now`, notify-tier `check:` row is announced on the `assist_satellite` in the freshest occupied room (motion/occupancy/presence within 10 minutes, or on), as well as sent to the phone. […]
- **The brief and the weekly report are not findings** (`notify_router.compose_brief` / `compose_note`). Each has its own composer and never goes to `_send_notification` as a one-row "finding", so the two messages designed NOT to be a list of problems never arrive as "brAIn found a problem" with "[info]" in front. The weekly report is not a message at all since #1902: it is a note in Insights › Notes (`notes_store`, `docs/notes/insight-cards.md`), and its push is `compose_note`'s "brAIn left a note" with the note's title.
- **The decision to send a brief is made before any model is asked** (`panel/brief.py`). […]
- **A send answers with a receipt, and the receipt says what nothing can** (`ha_mcp_server.send_notification` / `_notification_receipt`, `notification_history` over `GET /api/deliveries` (`server._deliveries_window`), `scripts/ha-notify.sh`'s `api_post`/`receipt`). […]

## Answers from Home Assistant (requests, buttons, Reply, Repairs)

- **An answer given somewhere else is a REQUEST, never a write** (`panel/finding_requests.py` + `custom_components/brain/requests.py`). […]
- **Buttons on a notification are gated on the one signal that is not a guess** (`notify_router.can_answer` / `actions_for`). Only a `mobile_app_*` service gets `data.actions`: every other notifier takes `data` and means something different by it or nothing at all, and a payload built on a guess is how a working notification stops arriving — a missing button is the much smaller loss. […]
- **Reply continues the case, and nothing about it settles anything** (`notify_router.ACTION_BEHAVIOUR` / `finding_requests.ACTIONS` / `server._reply_to_finding`). […]
- **A phone reply that ends a case is answered with an Undo** (`PHONE_UNDO` / `_undo_from_phone` / the `undo` notification action, both `ACTIONS` tuples). The confirmation carries the toast's own token, found by the finding's ts within `undo_store.TTL_S`, so the phone's Undo puts back the row, the settled key, the memory line and every rule the correction wrote. `undo` is absent from `VERBS` (it takes an ending back) and from the Repairs menu (it is offered nowhere a case is still open).
- **A finding waiting on somebody is a Repair, and an issue is STATE where an event is NEWS** (`findings.FindingsWatcher.sync_issues` / `REPAIR_STATUSES` / `repairs.FindingRepairFlow`). The mirror fires a `brain_finding` per new row and counts the open ones; Repairs is where Home Assistant puts the things that need a person, and it is read by people who never open the panel. […]
- **The Repairs reason box cannot carry a fix** (`interpret.SURFACE_ENDINGS`). It sits under "Not a problem" with the dialog's own "I've fixed it" beside it, and words there read as `done` would settle the row as fixed with no `exception:` rule on the entity, a trail claiming the person fixed it, and an answer that lapses into a recurrence while the check still reports it. […]

## The mirror, the watcher and the HA entities

- **The findings watcher's roster is primed in full, and a snooze is not an ending** (`findings.FindingsWatcher.prime` / `_rows`, `findings_store._publish_state`'s `snoozed`). `prime` adopts the id watermark AND the status snapshot, so the first poll after a restart does not replay `brain_change` for every `fixed` row. […]
- **`todo.brain` is To Do and nothing else** (`custom_components/brain/todo.py`, named "brAIn to-do", unique id unchanged). A finding is a decision, which is the queue's (Today, Repairs, `binary_sensor.brain_needs_you`), and it joins this list when somebody presses Add to To Do; an undecided finding never sits among agreed work. […]
- **The Open findings sensor counts the queue too** (`findings_store.QUEUE_COUNT`, set to `server._queue_count` at import; `sensor.BrainOpenFindingsSensor` reads `queue_count` off `status.json`), so an open question or suggestion is counted the same as the badge. The store cannot ask `cases` (which reads the store), so the panel hands it the callable, `open` is the queue when it can be counted, and the findings alone ride as `findings_open`.
- **Urgent is not the same as repeated** (`notify_router.SAID_ONCE_SOURCES`). A critical row that is `now` goes out through quiet hours and climbs the ladder; a freezer that is warming goes out the same way and does not climb it, because asking again changes nothing until it is worse. It is sent a second time when the reading has risen a further `safety.FOOD_WORSE_C` (`server._say_worse`). With no phone set, or one that did not take it, Home Assistant's own notification carries it, as for a leak.
