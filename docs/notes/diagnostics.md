# brAIn: health, doctor, reports and the corpus

The health verdict and sensor, brain doctor and --deep, the rehearsal, problem reports and faults, diagnostics payload, capture and the corpus.

Part of the project notes (see `CLAUDE.md` › *Where the notes are*). Read this file before changing what it covers; add a rule here, in two or three sentences, not in `CLAUDE.md`. A rule that ends in […] has more behind it: search for its first words in `docs/notes/detail/diagnostics.md` before changing what it holds.

What each rule cost to learn is in `docs/notes/history/diagnostics.md`. Tests named here were removed in November 2026 with the old suite; the rules they held still hold. The eval harness (`tests/evals/`, `evals.yml`) went with it, and its rules are kept in the history file.

## Problem reports and faults

- **One problem, one text file, written when it happens** (`panel/reports.py`). Every other tool for answering "what went wrong" is pull-shaped (`brain doctor`, ⚙ → Diagnostics, `brain report`), so by the time anybody looks, the journal row that would have explained it is one of thousands. […]
- **A report whose faults are buried is a report nobody reads** (`reports.faults` / `faults_text`, `_diagnostics_payload`'s `faults`). […]
- **Home Assistant not answering is one fault however many reads it took down, including the ones that do not say so** (`reports._ha_down_keys`, `snapshot.collect`'s `_mark(..., core=True)` and `core_failed`, the summary's `snapshot_core_failed`, `upstream.blind_rows(data, faults)` and the Screens `ha` reason class). […]
- **A failed run's fault row names what it was about and when** (`reports._run_subject` over `extra.title`/`label`/`category_title`/`about`/`id`). The subject is in `what`, which is stable per card; the latest occurrence's time is in `detail`, because the devloop fingerprint folds digits and keeps words and a weekday is a word. `_generate`'s journal lines carry `title` (`_card_label`); an engine run's line carries no subject because `engine.py` is the human's to change, and its row reads as before.
- **A lone timeout is no fault, and one cause on several subjects is one row** (`reports._lone_timeout` / `TIMEOUT_REPEAT_WINDOW_S`, `_faults`' grouping, `_run_action`). […]

## The health verdict

- **A verdict on the add-on itself, because every failure it has shipped was a quiet one** (`panel/health.py`). A listener that died, a credential that expired, a consolidator running and landing nothing — each visible from inside for hours before anybody noticed from outside. […]
  - **A verdict whose remedy is to do nothing is not a verdict** (`usage_store.NEEDS_NOTHING` / `needs_nothing`). […]
- **A learning loop that produces nothing is a problem even while its process runs** (`health._learning_problems` / `LEARNING_LOOPS` / `LEARNING_STALL_DAYS`, `server._learning_diagnostics`). […]
  - **A loop with nothing to do is not stalled; one that had work says what is holding it** (the rows' `idle` and `holding`, `STUDY_WAIT_S`). A study is due when a request never started or one failed; the week's own one held back by a pause or a limit is said under the switch (`weekly_study.status`) and is no fault. […]
  - **A quiet learning loop is said where the household reads what brAIn learned** (`learning._learning_quiet`, `#featQuiet` under ⚙ › Features › Learning loop).
- **A regular job that stopped coming is one finding and one problem, judged from one table** (`on_time.JOBS` / `row` / `late`, `areas/on_time.rows`, `sys.regular_jobs`, `health._late_jobs`). A new thing brAIn delivers on a schedule gets a row there with how long it may stay away. Something brAIn looked at and found nothing to say in counts as having come (`on_time.done(quiet=)`), so the morning brief, silent on purpose, is not in the table.
  - **"Could not look" clears nothing**: one job whose own record cannot be read makes `on_time.for_checks` answer None, and the check does not run. The clock starts again after brAIn itself was off, because a week it was not running is nobody's late report.
  - `health.problems` marks the row `finding`, and the morning brief leaves those out of its health line, because the finding is already its news.
- **Tasks that keep failing are a problem while their listener runs** (`health._task_runs` / `TASK_SOURCES`, `journal.summary`'s `failed_in_a_row`). Three in a row from one source, gone at the first that works: counted over every row the journal holds and never over `summary`'s hours, or a daily task never adds up and old failures end by themselves, and left out for what is switched off, which has no next run to end it. A refusal, a stop, the usage limit and a refused sign-in neither count nor clear it, so a new ending has to be journaled under the word it is (the camera policy's is `denied`; a refusal the listener journals as `error`, for tools outside a task's scope, does count) and a run that never started carries no model.
- **A pool process is not a pool answering, and a restart owed is something to do** (`health._assist_daemon` / `_restart_owed` / `POOL_HEARTBEAT_STALE_S`, `server._daemon_rollcall`'s `heartbeat_age_s`). […]
- **`get_health` hands a model the roll-call with its reasons** (`ha_mcp_server.get_health`). A stopped daemon this configuration did not ask for carries its `not_used` sentence ("not used (fast mode)") instead of a bare `false`, because `assist_listener: false` beside "everything brAIn runs is running" read as voice being down. A bare `false` is a daemon that should be running, and `health.problems` names every one of those.
- **"Assist healthy" follows whether voice answers** (`custom_components/brain/assist_health.judge`, no HA import). The pool's `/health` is served by its HTTP thread, which answers `ok` whatever its main loop is doing, so the pool stamps `loop_at` every loop and `health_status` says `stalled` with `loop_age_s` past `LOOP_STALL_S` (150, equal to `HEARTBEAT_FRESH_S` and `health.POOL_HEARTBEAT_STALE_S`). […]
- **Whether each surface really has the tools is asked of Claude Code, and it is free** (`panel/house_tools.py`, `server._house_tools_loop`). One CLI per surface (chat and terminal, voice, tasks, cards), started in that surface's folder with the flags that decide its servers, is sent `initialize` and `mcp_status` control requests and no message: no model run, no transcript, no hook, no sign-in needed. […]
- **`sensor.brain_health` never goes unavailable, and a stale verdict is not a healthy one.** HA hides the attributes of an unavailable entity, so an entity that vanishes takes its own explanation with it — and this is the entity somebody looks at precisely when the others have gone, so "the panel has published nothing" is a *state*. […]
- **A Resident held by an allowance is not "everything is running"** (`RESIDENT_STATE["held_since"]`, `health._resident_problems`). […]

## The diagnostics payload and the run journal

- **Diagnostics is one payload with three doors** (`server._diagnostics_payload`): `GET /api/diagnostics`, the mirror at `/config/.brain/diagnostics.json` (written after every checks pass and hourly from `_checks_loop`, skipped on a dev checkout with no `/config` — same rule as the findings mirror), and the integration's `diagnostics.py`, which is what puts something behind Home Assistant's own **Download diagnostics** button. […]
- **A run journal nothing reads back is a run journal that only exists in somebody else's bug report.** ⚙ → Diagnostics renders `/api/diagnostics` (the one payload), fetched when the dialog opens and on ⟳ and **never on a timer**: this is something you look at, and a poll behind a dialog nobody has open is a request per viewer per interval for an answer that changes hourly. […]
- **The run journal counts what the log only mentions** (`panel/journal.py`). One JSONL line per Claude run of any kind and per checks pass, hooked in `engine._run_cli` (every `-p` run, whatever happened to it), `chat_session._normalise` (the `result` event) and `server.run_checks`, with a fixed outcome vocabulary (`journal.OUTCOMES`) so a bundle can say "3 of 12 insight runs ended `unparseable`". […]

## brain doctor and --deep

- **`brain doctor` says the plumbing is connected; `--deep` does the thing** (`panel/doctor.py`). A token present, an MCP handshake, a daemon with a pid — every one of those is true on an install whose credential died, whose automation listener is holding a folder open with nothing behind it, or whose allow-list has stopped letting a read through. […]
- **"Is brAIn working" is one press at the top of Diagnostics, and its answer is the header** (`#deepBox` / `renderDeep` / `deepCountLine`, `doctor.run_deep`'s per-stage `at`). The deep check is **Run all tests**, first in Diagnostics, still a press and never a timer (it spends Claude runs). […]
- **A storage collection's id comes from the NAME, and the deep check stated both** (`doctor.FIXER_HELPER_NAME` / `_ensure_helper`). […]

## The rehearsal

- **The suite tests the checks on fixture houses; the rehearsal tests them on YOURS** (`panel/rehearsal.py`). Every late bug in this add-on's history lived in the one place a suite cannot see: this install's HA version, its integrations, its data shapes. […]
- **A guard that refuses has to change the next attempt, and the rehearsal's could not** (`rehearsal.sweep`). `automation_writer.apply` refuses a duplicate id, correctly, so litter left by an earlier run must be cleared before planting or every run after it fails identically. […]
- **The sweep was a step inside a run, so the only way out of its failure was the run.** So `sweep_only` is a press of its own (⚙ → Developer, `brain doctor --sweep`, `POST /api/doctor/rehearse/sweep`) that creates nothing, asks no model and spends nothing; a person is never asked to edit `automations.yaml` by hand for what the panel can do. […]
- **A successful mutation answers `result: null`, which is the same value as a refusal** (`ha_data._ws_calls`). `_ws_commands` hands back Core's `result` field per command and `None` for anything that went wrong, which is right for every command that ASKS for something and wrong for one that CHANGES something: `input_number/delete` answers `result: null` on success. `_ws_calls` reports `{ok, result, error}` and `_ws_commands` is layered on it, one round trip, because two would be two chances to disagree about what Core said. A fake must return `null` where Core does, not a truthy `{}`.
- **Removing an automation does not remove its entity, and verifying otherwise reverted the removal** (`server._wait_for_gone` / `_is_restored_orphan`). […]

## Capture and the corpus

- **A prompt is the one part of this add-on no test has ever run** (`panel/capture.py` + `tests/corpus/`). `_CARD_CONTRACT` is ten kilobytes of output rules shared by two prompt builders, and nothing in the repository puts either of them in front of a real house or a real model. […]
- **A corpus entry is frozen, and nothing regenerates it.** Nothing may, because **an entry whose expectations are regenerated from the current code cannot fail when the code changes**, which is the one thing it exists to do. Every timestamp inside one is relative to the snapshot's own `now`, which is stored with it, so a replay next year grades what a replay today does. […]
- **How a house failure becomes a case.** A first look that ended Wrong or missed reaches the corpus through the devloop's `corpus` stream, which files a `brain-corpus` issue through the same Review/Send gate; the cloud loop adds it to `tests/corpus/entries/` frozen.
