# brAIn: notifications, Repairs and HA-side answers: history moved out of docs/notes/notifications.md

What each rule in `docs/notes/notifications.md` cost to learn. None of it is needed to follow the rules; it is here for the next person who wonders why the router, the tiers, the dispatcher, the delivery ledger, Repairs, the requests from Home Assistant or `todo.brain` work the way they do. Pointers to tests under `tests/` name files that were removed in November 2026 with the old suite; the rules they enforced still hold.

## The router, tiers and escalation

- **A notifier that wakes the house is a notifier that gets deleted, and severity is the wrong axis for it.** There was a sender and no router: five callers handed new findings straight to one notify service and the whole policy was a service name and a severity floor, so `sys.disk_low` at 03:40 was a phone lighting a bedroom about something still true at breakfast.
- **A notification that cannot be answered twice is one people learn to ignore, and one that arrives for everything is one people delete.** Every row above `findings_notify_min_severity` was pushed once and never again, so the floor was the only dial anybody had: lowering it to hear about a freezing pipe let a dying battery through the same door, and raising it silenced both — *"only very critical things need to be escalated; otherwise users can see info in a card"*. The notify tier is exactly what shipped before the tiers. The floor's default moved to `critical` when the tiers arrived, and a test read `config.yaml`, `run.sh` and `DEFAULT_MIN_SEVERITY` together.
- **What may ring a phone is a few presses on ⚙ › Notifications** (#1598).
- **The notify tier is a judgement and the escalate tier is not, and the dispatcher only ever sees the first.** `notify_router` decided a row's loudness and its timing from tables keyed on producer names, and a freezer drifting at 22:40 went out under "brAIn found a problem" with `[warning]` in front, or was held to 07:00 because its producer was not on a list. `test_an_escalating_row_is_sent_first_and_never_shown` held the escalate-first rule, mutation-checked by moving the call above the escalate branch; the deterministic fallback was driven over eight failure modes inside and outside quiet hours against a baseline taken with the gate closed.
- **A subject a phone heard about this week is not pushed again unchanged** (#639). "History has gaps" was told on Tuesday and filed again on Thursday. A released hold was once titled "kept one thing for now", which read as a push about holding one back.

## The delivery ledger and what it learns

- **Every message is a line in a ledger, and the tag is the thread back to it.** When the tag arrived, `test_a_batch_carries_none_because_it_could_not_say_which` changed to assert *no buttons* rather than *no data*. `mobile_app_notification_cleared` was newly subscribed by the bus for the ledger.
- **Alerts that stop reaching the phone are said everywhere else, and the next one that arrives takes it back** (#1837). A night of failed pushes about a freezer and a lock told nobody.
- **A pattern in what somebody swipes is a question, never a setting.** Without the rule, the confirm template would have filed "Confirmed by the homeowner: You dismissed 9 of 10…" into memory.

## Other senders

- **The brief and the weekly report are not findings.** Both were handed to `_send_notification` as a one-row "finding", so the two messages designed NOT to be a list of problems arrived as "brAIn found a problem" with "[info]" in front.
- **A send answers with a receipt, and the receipt says what nothing can.** A chat said *"I can't confirm it arrived"* twice in two conversations (filed as an unmet request). The cause was what it was handed: the MCP tool returned Core's REST answer verbatim — `[]` for a notify, no service and no time — `ha notify` ran `curl -s` with no status check and printed *sent* over a 400, and the delivery ledger that does know when brAIn's own alerts went, where, and whether Core refused them was readable by no tool a conversation has. `tests/test_notification_receipts.py`.

## Answers from Home Assistant

- **An answer given somewhere else is a REQUEST, never a write.** `_end_finding` was extracted from `h_finding_verb` for exactly that, which is why `test_the_two_doors_produce_the_same_ledger_entry` drove both and compared.
- **Buttons on a notification are gated on the one signal that is not a guess.** `tests/test_brain_todo.py` drove the add-on's own writer straight into the integration's `requests.parse_action`.
- **Reply continues the case, and nothing about it settles anything.** `tests/test_finding_requests.py` drove the real drain with the analyst and the notifier stubbed and asserted the row was exactly where it was afterwards.
- **A finding waiting on somebody is a Repair, and an issue is STATE where an event is NEWS.** The mirror already fired a `brain_finding` per new row and counted the open ones; what nothing did was put them in Repairs. **The dialog IS the card** (#452); `test_cases` pinned the mirror's `views` beside the rows. Before the answered memory, the next poll raised the issue again and the dialog reappeared the moment it closed.
- **The Repairs reason box cannot carry a fix.** An interpreter reading "it's mains powered, there is no battery" as `done` settled the row as fixed: no `exception:` rule on the entity, the trail saying "you said you had fixed it" every pass, and the answer lapsing into a recurrence while the check still reported it (with `done`'s `hint` filing only the Resident's `memory_hint`). The SYSTEM prompt was changed to say why a report does not apply is a `wrong`'s note.

## The mirror, the watcher and the HA entities

- **The findings watcher's roster is primed in full, and a snooze is not an ending.** `prime` adopted the id watermark and left the status snapshot empty, so the first poll after every restart compared against nothing and replayed `brain_change` for every `fixed` row. And the mirror dropped snoozed rows, so Dismiss read as an ending (`brain_case_ended`, the Repairs issue removed) and the row's return as a new case. The mirror kept the newest 50 while Repairs took the OLDEST 25.
- **`todo.brain` is To Do and nothing else.** It used to show the open findings beside the accepted chores, so the app held five where the panel's list held four and an undecided finding sat among agreed work.
- **`todo.brain` lists what To Do shows — open and not snoozed.** Snooze on a To Do row lived in the cases' sidecar the mirror never read, and the mirror was rewritten only on a to-do write, so snoozed chores stayed in the To-do app.
- **The Open findings sensor counts the queue too.** It read the findings mirror's findings-only `open`, so an open question or suggestion was a badge of 3 beside a sensor of 2.
