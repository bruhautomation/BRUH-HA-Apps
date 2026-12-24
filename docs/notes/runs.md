# brAIn: how Claude runs are made and counted

model_plan and jobs, the run queue, turn caps and landing, flags and session ids, the journal and shell rows, rate limits, loop supervision.

Part of the project notes (see `CLAUDE.md` › *Where the notes are*). Read this file before changing what it covers; add a rule here, in two or three sentences, not in `CLAUDE.md`. A rule that ends in […] has more behind it: search for its first words in `docs/notes/detail/runs.md` before changing what it holds.

## Planning a run: jobs, models, flags and session ids

- **Every run is planned by JOB, and the shell half reads the same table** (`panel/model_plan.py` / `engine._run_cli(job=, effort=, schema=)`). Haiku looks, Sonnet thinks, Opus acts, Fable is a press, so a yes/no over a hundred rows does not cost what a repair costs. […]
- **A budget keyed on the plan is a budget the plan walks round** (`model_plan.run_tier` / `tier_of` / `guard_override`, `resident.Ledger(tz=callable)`). The Resident ledger charges the tier of the model actually sent (`meta.model`) and asks `allows` about the tier the run will really take, because a charge by the table's tier lets the dial or a typed model spend against the wrong allowance. […]
- **`presence` is a nightly Sonnet job at medium effort that never steps up** (`model_plan.JOBS`, `server._presence_reflect`). Reading how a household talks to brAIn and revising a paragraph about how to be is a judgement, so it sits with the thinking jobs, may step down on a lighter plan, and its timeout is 240s (`presence.REFLECT_TIMEOUT_S`). […]
- **A reply the CLI validated beats a reply parsed out of prose** (`server._answer`). First-look verdicts, fix plans and results, intents, curiosity answers and the card contract each carry a schema, and a run that carried one answers with `data` — the object the CLI checked before it was sent — which `_answer` prefers over `extract_json` of the text. […]
- **A structured answer needs the tool that carries it** (`engine.run_claude` / `--tools ""`). `--json-schema` is answered through the CLI's own `StructuredOutput` tool, and `--disallowedTools "*"` denies that tool too, so a "no tools" run with a schema spends its turns asking for a tool it cannot have and answers in prose. […]
- **An optional CLI flag is asked of the CLI before it is sent** (pool `cli_supports`, classic listener `CLI_HELP`), and in the panel `--effort` and `--json-schema` are **optional requests and the run is not**. The panel's `_rejected_flag` reads the CLI's own "unknown option" line and the run is retried without that one flag, because a CLI a version behind must not fail every scheduled run over a flag. […]
- **A run in the background loads brAIn's MCP server and nothing else** (`scripts/brain-mcp-scope.sh` for the automation listener, study and `brain ask`; `--strict-mcp-config` alone, as `engine.run_claude` sends it, for the consolidator, which has no tools). […]
- **A session id is spent by the first attempt that reached the API** (`engine._run_cli`). The CLI refuses a transcript id that already exists ("already in use") before sending anything, so every re-spawn — the 529 retry, a flag retry, a refusal retry — mints and claims a fresh id, and "Session ID … already in use" (`_SESSION_IN_USE_RE`) is recognised and answered with one more. Optional flags are recognised off the arg parser's own sentence and dropped with their real arity.

## The run queue and the loops

- **Claude runs have one queue, and it is not the store's** (`panel/run_queue.py`, `server._claude`). Every engine run the server starts takes a seat, because runs spawned on the default `to_thread` executor sit beside every store read with no limit and no order: its own executor, `SLOTS` (3, `BRAIN_CLAUDE_SLOTS`) at once, one seat never given to scheduled work, and waiters served safety, then press, then scheduled. […]
- **A loop nobody watches is a loop that stops silently** (`server._supervise` / `LOOPS` / `_loop_health`, `health._loop_problems`). Every long-lived task is started through `_supervise`, whose done-callback logs a death at warning with the reason. The worker marks a failed job errored and carries on, because one raising error path would otherwise leave cards queued for ever under an `ok` health. `/api/diagnostics` carries `loops`, and health turns a dead worker into `failed` and anything else into `degraded`, naming the loop.
- **Every supervised loop beats once a pass and has a stall threshold** (`server._beat`, `server._stall_after`, `LOOP_PASS_S`). A loop hung on an await otherwise looks healthy. The threshold is the first wait, three ticks and `LOOP_PASS_S` (two hours) for a pass that runs Claude turns behind the queue; the worker alone is judged by `busy_s` instead. Loop tasks live in `app["tasks"]`, made in `make_app` before the freeze, because a key set on a started app is aiohttp's DeprecationWarning.

## Turn caps, landing and retries

- **There is no turn cap on a panel run, and the wall clock is the only guard** (`engine._run_cli` sends no `--max-turns`). A structured reply the CLI validates against `--json-schema` is itself a tool turn, so any cap low enough to bind ends a run with every token spent and nothing filed, and raising the number is the same bug with a later date. […]
- **A turn cap is a runaway GUARD and never a budget, and the three that were options are gone** (`engine.LANDING_*` / `hit_turn_cap` / `scripts/brain-landing.sh`). A number a person is asked for is either low enough to bind (the run stops mid-thought) or one nobody should have been asked for. […]
- **And a 529 is not the run's ending while its budget is unspent** (`engine.OVERLOAD_RETRY_S`, 45 s by default / `overloaded`). The CLI retries inside a call and gives up on a wall it cannot see past, so `_run_cli` waits `OVERLOAD_RETRY_S` and tries the whole run once more, inside the run's own clock (no retry is started without room for it), and the journal says `extra.retried`. Once, because a second refusal in a row is the service saying wait longer than any run can.
- **A run a safety check refused is tried once on another model, and the API's words are never the answer** (`model_plan.REFUSAL_FALLBACK` / `refusal_fallback` and its `BRAIN_REFUSAL_FALLBACK` export, `engine.refused` / `REFUSED_MESSAGE`, the automation listener's `task_refused` / `refusal_fallback_model`, error code `safeguard`). […]

## The journal and shell rows

- **`outcome != "ok"` is not "this run failed": eight of the sixteen words are not failures** (`journal.OUTCOMES`, `journal.FAILURE_OUTCOMES` / `is_failure`). […]
- **The shell half records its own runs, and the panel books them once** (`journal.py record` / `record_shell` / `book_shell_rows`, `brain-run-source.sh`'s `brain_journal_record`). Study, the consolidator and the memory extractor cannot call `journal.record`, so without it their failures file nothing and their tokens count nowhere. The command line judges a run the way `_run_cli` does:
  - the envelope when there is one, the exit status when there is not;
  - 124 is `timeout` by name;
  - a failure carries the CLI's last stderr line;
  - a text run's tokens are read off its transcript, once per message id and never a cache read.

  It appends the row with `extra.shell`, nudges the tracker and always exits 0. `run.sh` creates the journal and the nudge file claude-owned, because the shell half runs as `claude`. The panel books unbooked shell rows on its scheduler tick through `_SHELL_HANDLERS`, the listeners an in-process row meets less the nudge. The mark (newest booked second, plus how many rows share it) sits beside the journal, so a restart neither re-books nor drops. **A shell row never meets the in-process listeners** (`record` skips `_notify` for one), or one run would be reported and counted twice.
- **A run made outside the panel is journaled through the panel's own journal** (`scripts/brain_run_journal.py`). The voice pool, the classic voice listener and the automation listener decide the outcome themselves (a task's `fail_code`, a voice turn's verdict) rather than reading it off an exit status, so they write through this script instead of `brain_journal_record`. […]

## Usage limits

- **A usage limit is a pause, not a failure** (`journal` outcome `rate_limited`, `server.RATE_LIMIT_STATE` / `_journal_rate_listener`). It is not in `FAILURE_OUTCOMES`, because a limit is the account doing its job and a problem file per refused card is forty files about one fact. […]
- **A rate limit is not a failure and is still said** (`reports._rate_limited_row`, `RATE_LIMIT_STATE`). Health stays `ok` over it, but a day where the account refused most runs is a fact, so a fault row names the share and the reset once it is ≥10% and ≥5 runs (`reports.RATE_LIMITED_SHARE` / `RATE_LIMITED_MIN`).
- **The limit's message is read by its shape, and its own reset time ends the pause** (`journal._RATE_LIMITED_RE`, `journal.limit_resets_at`). The window's name changes with the plan ("your limit", "your 5-hour limit", "your weekly limit"), so it is "hit your <a few words> limit" or a limit followed by "resets", neither crossing a sentence end. […]
- **The usage-limit pause reaches the tasks Home Assistant hands brAIn** (`usage_store.PAUSE_FILE` / `write_pause` / `pause_state`, `server._publish_rate_pause` / `_restore_rate_pause`, `automation-listener.sh` `task_gate pause`, `bridge` `unattended`, `__init__._unattended`). […]
- **What the limit cost is tallied per house day, outside the journal** (`usage_pressure.note_run` / `week`, `server._journal_limit_listener`, in `_SHELL_HANDLERS` too). The journal keeps about two thousand lines (`journal.MAX_LINES`), under a week on a busy house, so the weekly report could not count Tuesday's refusals by Sunday.
- **Near the end of a window the Resident spends on the checks the household has confirmed** (`usage_pressure.tight` / `order`, `server._pressure_order`, `DEFERRED_CHECKS`, `health.deferred`). […]

## Tasks and game runs (the automation listener)

- **A game line resumes its player's session on the game's channel, and only a conversation becomes the chat** (`automation-listener.sh` `task_game` / `task_session`, `bridge.async_send_task_full(session_id=)` and the result's `session_id`). The Minecraft companion's quick runs keep one CLI session per player for 20 minutes so "make it taller" means the tower a minute ago. […]
- **A long window gets turns in proportion**: the listener's 200-turn guard is sized for 15 minutes, and a task with a longer window (a game job's hour) gets `MAX_TURNS × window / 900`.
- **The listener's two rows land in the order the runs happened**: the first run's row is started before the retry, and `journal_task` waits for the previous background writer (`journal_task_pid`, local to `process_task`) before it starts the next, because "the last row for this task" is read as the ending.
- **A task nobody waits for is stopped**: a waiter that asked `stop_on_cancel` leaves `tasks/<id>.cancel` when cancelled and the listener's `task_wait` kills that run's tree within a second (`stopped`, which the journal reads as on purpose); a cancel there before the task starts runs nothing.
