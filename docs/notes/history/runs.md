# brAIn runs: history moved out of docs/notes/runs.md

What each rule in `docs/notes/runs.md` cost to learn: the release that got it wrong, the report that showed it, and the tests that once held it. None of it is needed to follow the rules; it is here for the next person who wonders why a run is planned, capped, retried or journaled the way it is. Pointers to tests under `tests/` name files that were removed in November 2026 with the old suite; the rules they enforced still hold.

## Planning a run

- **Every run is planned by JOB.** Before 2.0 one `model` option answered every run, so triage — a yes/no over a hundred rows a day — cost what a repair cost, and a repair ran on whatever was cheap enough for triage. A typed `model` overriding every job is exactly what it did before 2.0. `tests/test_model_plan.py` drove a fake `claude` that recorded its argv, because "the job reached `JOBS`" and "the job reached the process" are different claims and only the second decides what Anthropic is asked for; it also grepped every `job="…"` the panel passed against the table, since an unknown job lands on the fallback tier silently.
- **A budget keyed on the plan.** The Resident ledger charged each run to its job's table tier, so `generous` put investigations on Opus against the Sonnet allowance, and a typed Opus put first looks on Opus against nothing.
- **`presence`.** It was Haiku at low effort among the closed-vocabulary looks, reading conversation titles, and the owner's report was that brAIn *"is not improving its personality"*; that is what moved it to Sonnet at medium effort with the thinking jobs.

## The run queue

- **Claude runs have one queue.** Since 2.0 about fourteen call sites spawned runs on the default `to_thread` executor, beside every store read, with no limit and no order, and the single-flight invariant the note once stated had stopped being true. The comment above `DOCTOR_JOB` was rewritten to say the doctor takes no seat. `tests/test_run_queue.py` exempted exactly the action gate's `_gate_decide`.

## Turn caps and landing

- **A turn cap is a runaway GUARD and never a budget.** `assist_max_turns`, `automation_max_turns` and `study_max_turns` were options on the Configuration tab and asked a person to choose a number whose only two settings were wrong. At that time the panel's caps were 40 for voice, 200 for an automation task, 40 for a card, 60 for a fix, 24 for the brief, the weekly report and an intent, none for `brain ask` and the chat, and 60 for study; the panel's own caps were later dropped altogether (next item), and only the shell half's remain.
- **There is no turn cap on a panel run.** The note's landing bullet had called the caps "large and invisible", and one of them was neither: the Resident's first look ran under `resident.MAX_TURNS = 4`, a structured reply the CLI validates against `--json-schema` is itself a tool turn, and a look that needed one more try ended `error_max_turns` — every token spent, nothing filed, and *Run (resident): ended max_turns* at the top of the next report, which is where the change came from (*"I really don't want to get 'max number of turns errors'. Get rid of that constraint."*).
- **And a 529 is not the run's ending while its budget is unspent.** A card died on *529 Overloaded* with fifteen minutes left, a card nobody asked for twice. `tests/fake_claude.py`'s `overloaded_then_ok` mode remembered "first" in a file rather than in the process, because each call is a fresh process.
- **A run a safety check refused is tried once on another model** (#680, #666; `tests/test_task_refusal_and_stop.py`). A task ended twice on "API Error: … safeguards flagged this message …", a classifier's false positive on one model, and a child read the same text in Minecraft.
- **A session id is spent by the first attempt that reached the API.** The 529 retry and a flag retry reused the minted `--session-id`, and the CLI refuses an id that already exists before sending anything, so the documented retry could never retry. `fake_claude` refused a reused id (`FAKE_SESSIONS_DIR`), and the old behaviour was shown failing first.

## Flags and structured answers

- **A structured answer needs the tool that carries it.** A "no tools" run with a schema under `--disallowedTools "*"` spent four to six turns asking for a tool it could not have; about 40% of measured runs then answered in prose, and a first look that could not be read put the whole batch on `watch`. `tests/fake_claude.py`'s `structured` mode refused `StructuredOutput` under a `*` deny, so the old flags failed on the same fake.
- **An optional CLI flag is asked of the CLI before it is sent.** `model_plan.env_exports` gained the voice effort export with this change.

## The journal

- **`outcome != "ok"` is not "this run failed", and five of the fourteen words are successes** was the note's lead until December 2026; `OUTCOMES` holds sixteen words today, and the note now counts them as they stand. `journal.summary` put every non-`ok` word in `failures`, where `reports.faults` renders the list, so the report that prompted 1.50.0 opened *what is wrong right now* with **`Run (healing): ended healed`** — an overnight repair that worked — carrying **no detail**, the fault shape nobody can act on. The row was carrying the answer the whole time: `record` takes `ok` from the caller and writes it down, `healing` passes `ok=True`, and the summary read past it. The set then moved **into `journal.py`** and `reports` reads it: `reports` had its own copy and `summary` had a different rule.
- **A run made outside the panel is journaled through the panel's own journal.** The pool, the classic listener and the automation listener ran Claude in processes of their own and none was recorded, so the highest-traffic Claude path was invisible to diagnostics and to the usage nudge.
- **The shell half records its own runs.** Study, the consolidator and the memory extractor could not call `journal.record`, so their failures filed nothing, nudged nothing and spent tokens nothing counted. When the two halves of the automation listener were merged, two definitions of `journal_task` in one script wrote two task rows for one run.

## Usage limits

- **A rate limit is not a failure and is still said.** 2.11.1 took `rate_limited` out of the failure count. The pause used to end on any success: a Haiku look succeeding every ten minutes was reopening it for the Opus cards, which is why it now ends only on a success on the refused tier (the note's "first successful run ends the pause" was folded into that).
- **The limit's message is read by its shape.** A letters-only class missed "5-hour": the run was `error`, a fault was filed per refusal, and the sign-in check said "not signed in" over a working sign-in.
- **Every unattended producer is held by it through ONE gate** (#1309). The gate used to ask the pause only under "No limit", so a house on a percentage budget had cards resting until the reset while the Resident started about a run a minute into the refusal.
- **The usage-limit pause reaches the tasks Home Assistant hands brAIn** (#1309 again). The pause lived in the panel's memory, so the automation listener never saw it: on one house 39 of 40 refusals in a day were `task` rows, automations calling `brain.run_task`/`brain.ask` and AI Task. A restart inside a refused window used to open the gate. The Resident's lone refusal on such a day was the run already in flight when a task's refusal set the pause.
- **Near the end of a window the Resident spends on the checks the household has confirmed** (#1674).

## Tasks from Home Assistant

- **The listener's two rows land in the order the runs happened.** Two unordered `&` writers put the answer above the refusal on a loaded CI runner, and "the last row for this task" read the refusal as the ending; `tests/test_task_journal_order.py` slowed the first write to show it.
- **A game line resumes its player's session on the game's channel** (`tests/test_minecraft_session_resume.py`). Until then only `kind: conversation` resumed, and it did so by exporting `BRAIN_CHANNEL=chat`, which a game line must never get.

## Loops

- **A loop nobody watches is a loop that stops silently.** `_worker` had no `except`. A failed fix whose own error-path store write raised (`atomic_write` re-raises `OSError`) killed it for good, and cards then queued for ever while `/api/status` said "queued" and health said ok.
- **Every supervised loop beats once a pass and has a stall threshold** (#638, `tests/test_every_loop_beats.py`). Ten loops had neither, so one hung on an await looked healthy. Loop tasks moved into `app["tasks"]` before the freeze because of aiohttp's DeprecationWarning (#637).
