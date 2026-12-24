# brAIn: memory, facts and guesses

memory.md and its one writer (the consolidator), the inbox, the facts store and its reconcile, hypotheses, occasions, the memory extractor hook, study sessions and memory clean-up.

Part of the project notes (see `CLAUDE.md` › *Where the notes are*). Read this file before changing what it covers; add a rule here, in two or three sentences, not in `CLAUDE.md`. A rule that ends in […] has more behind it: search for its first words in `docs/notes/detail/memory.md` before changing what it holds.

What each rule cost to learn is in `docs/notes/history/memory.md`. Tests named here were removed in November 2026 with the old suite; the rules they held still hold.

## memory.md and its one writer

- **Memory**: `memory.md` is the only thing that is "memory". The inbox, the hypothesis queue, and the change log are queues and audit trails, and are never injected into prompts. Every writer goes through the inbox — nothing writes `memory.md` except the consolidator. `POST /api/memory/consolidate` runs the same consolidator with `--once`; it does not become a second writer. […]
- **A consolidation pass rewrites a whole document, and is budgeted like one.** It is a single turn producing memory.md *plus* voice.md — up to 10 KB — so its Claude timeout is 480s, the same as an insight run. **Never swallow stderr on a pass that can fail for more than one reason** — 124 is `timeout`'s and says so by name; anything else carries the CLI's own last line. […]
- **A lock file's existence is not a lock, and its mtime is not an age.** `with_lock` takes `/config/.brain/memory/.consolidate.lock` with `exec 9>` and releases it with `exec 9>&-` — which drops the flock and leaves the file on disk for good, so the file says only that a pass has run at some point and its mtime says when the last one *started*. […]
- **Versioned memory: every change is a checked, attributed, undoable version** (`panel/memory_history.py`, `brain-memory-consolidate.sh`, plan 2.2, `docs/design/self-learning-plan-2026-11.md`). Under the plan's section 0 no person approves a memory change, so the change always applies and what stands in for the person is a deterministic check plus a history. […]
  - **Provenance** (`memory.provenance.json` beside memory.md, `memory_history.provenance`, plan 2.3). […]
  - **Bounded, not stalled** (`memory_history._evict`, plan 2.4). […]
  - **The nightly self-check** (`selfcheck_step` in the consolidator's daemon loop, once a day; `--selfcheck`). […]

## The queue on the page

- **A queue's list and a queue's count are one read, or they are two answers to different questions.** […]

## Clean-up

- **The clean-up applies what it is sure of** (`panel/memory_cleanup.py`, `memory_cleanup.auto_apply`, `server._run_memory_cleanup`, `/api/memory/cleanup*`, Knowledge › **Clean up**), and the rest waits for a press. […]
  - Under section 0, `wrong`, `duplicate` and `stale` apply at once: facts through `facts_store.forget_ids`, document lines through the consolidator's `--remove` — deterministic, exact lines (the `doc:N` line number picks which copy of a repeated line), a person's line refused whatever asked, kept as a `cleanup` version that `brain memory undo` reverses. A duplicate applies only while a copy stays (`DUPLICATE_SHARE`), so two rows calling each other duplicates keep one. What could not be applied (the consolidator busy for 30s, or missing) stays on the list.
  - `useless` and `error` stay on the list for a press. **The document keeps one writer**: Apply removes facts with `forget_ids` and turns each document line into a `FORGET:` line in the memory inbox (source `cleanup`) and starts a consolidation pass, so the consolidator strikes it exactly as it does for `brain memory forget`; unticked rows stay on the list, Discard clears it.
  - **What a person said is never offered**: every source `memory_history.is_person_source` accepts, `terminal` (`brain memory add`) and `exception:`/`judgement:` predicates stay out of the digest, and the document's person lines are not offered at all (`memory_cleanup.person_lines`). The one exception is an outlived brAIn-bug row (*Filing*, below), offered even when a person wrote it.

## The facts store

- **A facts store under the document, and the document stays the one thing you edit** (`panel/facts_store.py`). `memory.md` is prose and carries no provenance, and handing every run the whole document wastes it on the wrong room. […]
- **The document is the curated truth, and the store answers to it** (`facts_store.reconcile` / `server._reconcile_facts`). Whatever a person does to memory — `brain memory forget`, an edit to `memory.md`, a clear, the inbox ✕, an Undo — has to reach the store, or the store most panel runs read is curated by nobody. […]
- **A fact is filed as a claim about a thing, in whole words, once, and a fact about brAIn's own bugs dies with its release** (`facts_store.clean_subjects` / `resolve_area` / `clean_text` / `_folds` / `about_brain` / `outlived` / `_repair`, `memory_cleanup.OUTLIVED_WHY`).
  - **Subjects are things.** `ha_data.ENTITY_ID_RE` allows a digit-only domain, so a decimal ("69.98") and a file name ("automations.yaml") would be filed as device chips. […]
  - **One room is one area id at filing**, not only on the rail (`_fold_rooms` stays as the display-side net). `resolve_area` takes the exact id, then the area's name, the id read as words, then its aliases, compared by `_room_word` (`_room_key`'s fold, one function now), and drops a room no area is called while the area registry was readable. With no registry the subject is kept as written, because "could not ask" is not "no such room".
  - **Text ends on a word and names what it means** (`settle_text`, `name_registry_ids`). Over `MAX_TEXT` is `textclip.clip`; a text exactly at the cap ending on a letter was some writer's slice and is cut back to a word with "…". A 32-hex device or config-entry id becomes the device's name or the entry's title, or its first eight characters and "…"; an entity's own hex object id is left alone. […]
  - **A paraphrase or a newer reading of the same state replaces the older row** (`_folds`, at ingest through `near_dedupe`, and over the stored rows by `_repair`). Newest wording wins, `first_seen` is the earliest, and `folded` carries a short provenance list. […]
  - **A machine's reading of one moment lives two days** (`facts_store.is_moment` / `MOMENT_DAYS` / `REPAIR_VERSION` 2). A fact naming a recent window or the present ("moved across 69–72 °F in the last 12 hours", "frozen right now"; `_MOMENT_RE`, with `_DURABLE_RE`'s habits excepted) from a machine source gets `expires` two days after it was said, through the ordinary `_expired`; never `KEEP_SOURCES`, never a row with a predicate. The repair gives a stored one the same life from its `ts`, so last month's ages out on the first pass.
  - **Every row carries the `version` it was filed under** (`ADDON_VERSION`, read at call time). `about_brain` is true only when the text says something is broken (`_BROKEN_RE`) AND the fact is about brAIn: a subject among the `brain` integration's own entities (`self_entities`, off the registry's `platform`), or text naming brAIn, "the add-on", MCP or a snake_case tool. […]
  - **The store is repaired once per rule set and per amount of context** (`REPAIR_VERSION`, `_repair_mark` in the reconcile state, checked ahead of the digest's early return), so the registry arriving after boot repairs again. The repair keeps a well-shaped entity the registry no longer lists (the orphan rule ages it out) and stamps an unversioned brAIn-bug row with the running version, so it expires at the next upgrade.
- **Bounded stores: the knowledge ledger keeps fingerprints and lets bodies go** (`knowledge_store._retain`, plan 2.4). Retention is age plus reference count, never position: every re-add of a fact is a reference (`hits`, `last_seen`); a body unseen for `RETAIN_DAYS` (180, four times that past `KEEP_HITS` references) leaves, and over `MAX_FACTS` the least referenced, longest unseen goes first. […]

## Knowledge on the page

- **Knowledge is browsed by what a fact is about** (`facts_store.browse(subject_areas=)` → `facets.subjects`, `paintFactSubjects`). **One room is one row however many ids it was filed under** (`facts_store._fold_rooms` / `_room_key`): area facets that name the same room (case-folded, a trailing "room" dropped) fold into one whose id is every id joined by `|`, which `browse` reads back as any-of. […]
- **Knowledge opens on what people taught, and what brAIn keeps by itself is a group of its own** (`facts_store.is_record` / `TAUGHT_SOURCES`, the **Kept by brAIn** chip). […]
- **A subject is said in household words, and an app's world comes after the house** (`facts_store.app_subject` / `subject_word`, `kSourceLabel`). […]
- **What each run is handed is said on the page, read off the code that hands it** (`panel/context_map.py`, `server._context_sources` / `h_memory_context`, `GET /api/memory/context`, Knowledge › **What brAIn brings to a run**, Ask's **⋯ › What brAIn brings**). […]
- **A Knowledge chip points somewhere the fact does not already say** (`makeFactRow`): a subject chip whose words the fact opens with ("Kitchen ceiling light: …" over "Kitchen ceiling light") is replaced by the fact's room (`subject_room`, a link when the browser holds that room's subject, plain words when not), or left out when there is none.
- **Knowledge says a few exact shapes of brAIn's own scaffolding plainly, and never changes the stored fact** (`facts_store.shown_text`, `shown` on the browse rows, `factShownText`). The stored `text` is the key and memory.md's reader reads it whole, so only the screen changes, and only for: the two endings' templates (`brAIn reported/guessed: "…". The homeowner says that is … because: …` → the statement alone, "Not a problem in this home: …." / "Not true here: ….", with the household's reason as `shown_source` on the browse row, drawn in small type under it as "You said: …" (`.kfactsource`) — the two run on as one line read as a feedback log, not a fact about the house); a sentence carrying a backticked `brain …`/`ha …` command, dropped when another sentence remains; a fix's record (`brAIn fixed this on <date>: <finding> — <changed>` → "brAIn fixed this on 1 Dec: <finding>.", the `changed` lines being the fix run's developer lines by the `fixer` contract, kept in the stored record); and Home Assistant's own configuration files by name (`automations.yaml` → "the automations file"). Every other sentence — a device parameter number included, which cannot be told from a real figure — is shown as written. The memory extractor's prompt asks for one plain sentence with no file names, commands or parameter numbers.

## Guesses

- **Hypotheses replace open-ended questions**: capped at 3 open, 14-day expiry, answered ones become plain memory lines and the record is settled. Rejected ones become a capped dead-ends block.
- **A guess is filed with the day it means** (`hypotheses.absolute_days`, `cases._from_hypothesis`'s `asked_at`). "Yesterday afternoon" read a week later is a different afternoon, so `propose` writes today / yesterday / this morning / last night / tonight / this afternoon or evening as the weekday they meant, and the question card says "Asked N ago".
- **Dismiss on a question is a snooze the hypothesis store understands** (`hypotheses.snooze` / `_asked_at`).
  - The guess stays `open`, leaves every screen, and does not hold one of the `MAX_OPEN` slots while it sleeps, so brAIn can ask something else meanwhile.
  - Its TTL runs from `max(ts, snoozed_until)`, so a guess dismissed on day 13 is not expired the morning it comes back.
  - The two shell retirers (`brain-memory.sh`, `brain-memory-consolidate.sh`) and `brain-learn.sh`'s slot count read the same rule. Three writers of one queue disagreeing about which guesses are live is the drift.
  - `/api/findings` does not hand a sleeping guess back as a loose card.
- **A guess answered in Home Assistant is a request, not a write** (`requests.write_hypothesis_request`, `finding_requests.HYPOTHESIS_KIND`, `server._apply_hypothesis_request`). […]

## What people do by hand

- **brAIn keeps what people do by hand and never asks a model why** (`panel/manual_ledger.py`, read by `habit_lookup.py`). A daily Claude run did ask, until 5.9.0 (`curiosity.py`): it almost never found a reason. Do not bring it back without evidence that the answers are right.
- **Locks, alarm panels and the domains that track where people are are never kept there** (`manual_ledger.EXCLUDED`), a refusal rather than a ranking.

## Occasions

- **The weather is arithmetic, a calendar is somebody else's text, and an occasion is a fact that expires** (`panel/occasions.py`).
  - **The read.** It is nightly-ish (`INTERVAL_S` 12 h), over `_ws_calls` with `return_response` (`weather.get_forecasts` daily and hourly, `calendar.get_events` for the opted-in ids only). A refusal is named, never read as a quiet week.
  - **Weather needs no model.** Frost, heat, heavy rain and gale come from `notable_weather` over the forecast's own numbers, with Fahrenheit converted, and rain and wind converted at the fetch from the units the entity's attributes name (`metric_rows`). A daily row stamped exactly 00:00 UTC (Open-Meteo) and an all-day event's bare date are calendar dates in the house's zone, never a moment to convert. A model rewriting "−3 °C" can only get it wrong.
  - **Calendars.**
    - They are opted in through `settings_store.occasion_calendars`: default none, `clean_calendars` refuses anything not shaped like `calendar.x`, and an unreadable value falls back to none.
    - Every title and description goes through `untrusted` (instruction-shaped lines, role markers, fences, tool-call shapes, unlock/turn-off lines and URLs stripped) and is fenced as numbered data.
    - The Haiku turn must cite `event:<n>`. Its numbers must be in that event, its kind is a closed set that excludes weather, its dates are clamped to the event and the window, and health words are dropped.
  - **Filing.** Occasions are filed through `facts_store.add(source="occasion", predicate="occasion", expires=…)`, the writer of `expires` that `retrieval_block` honours. A forecast that answered takes out the weather facts earlier ones filed that it no longer says (`forget_replaced`); a refused one takes out nothing.
  - **A closed gate.** It keeps the calendar occasions an earlier read found rather than blanking them. "I could not ask" is not "nothing is coming".
  - **Never acts.** This module has no route to a service call or a proposal.
  - **A weather entity that is not answering is not asked, and that is not a failure** (`occasions.weather_down` / `retry_due` / `RETRY_S` / `WEATHER_DOWN`, `server._occasions_weather_retry`). […]
  - **A weather entity down for a day is reported** (`occasions.down_since` / `down_too_long` / `DOWN_REPORT_S` / `WEATHER_GONE`): the store keeps `weather_down_since` (the first read that found it down, carried through retries and restarts, dropped by the first read that answers), and past `DOWN_REPORT_S` the snapshot marks `forecast` unavailable with a plain reason, so the house hears it through the snapshot-key path; a shorter outage still says nothing.

## The memory extractor hook and study sessions

- **The terminal and the chat teach memory, off Claude Code's own `Stop` hook** (`scripts/brain-memory-extract.py`, wired in `run.sh`'s settings beside the `PreToolUse` snapshot). Voice files facts with `remember_fact` during the turn; this is how the two typed faces teach. Four rules. […]
- **The memory extractor reads what is new, from somewhere that costs nothing** (`brain-memory-extract.py`). It runs from `CLAUDE_HOME` with its own `--system-prompt`, `--tools ""`, `--strict-mcp-config`, `--setting-sources ""` and the engine's isolation settings. Those settings are written out in the script and must equal `engine.isolation_settings()`, because the hook must start without the panel. […]
- **The extractor files only what the PERSON said as theirs** (`brain-memory-extract.py` `grounded`, plan 2.3). A model can lift a "fact" out of the assistant's reply — which may be a tool's output, a file or a web page it read back. […]
- **A study session runs with the analyst's tool lists, and is refused if it cannot read them** (`scripts/brain-learn.sh`). […]
- **A study finding is titled by what was studied, never by what was asked** (`brain-learn.sh`'s `study_title`, `STUDY_TITLE_CHARS`). A curriculum topic is "Study: <its label>"; a free-text topic is the person's request as typed (the ask bar, a chat's Study), so its findings take the run's own `topic` field (two to five words, at most 40 characters), and plain "Study" when the run gave none, gave more than that, or gave the request back. The prompt also says a finding's `fix` leads with the change that resolves it, a side step after it.
- **A study finding is raised on what the run SAW, and a conflict's step is the condition on the automation to change** (#2493; `brain-learn.sh`'s `seen` / `change`). […]

## The deep check's memory probe

- **A drained queue is the proof the memory pipeline ran** (`doctor.stage_memory`, `doctor.MEMORY_FACT_PREFIX`). […]
- **The drain is per pass and the filing decision is per fact, and nothing reconciles them**: deciding which of twenty queued lines should have survived is the model's judgement, and re-deriving it would be a second consolidator. So the pass stops the case being silent instead: it logs when it consumed lines and left the document unchanged, and counts the corrections among them separately, because those are the ones somebody typed by hand and is waiting to see the effect of.

## The presence loop

- **The presence loop is not memory** (`presence.py`, `docs/design/presence-loop.md`). […]
  - **So is the learned paragraph, and the run that revises it reads Ask** (`_presence_exchanges`, `presence.exchanges_from`/`budget_exchanges`, `write_learned`): it is handed what a person said to brAIn and the last thing brAIn said before they spoke again (conversations sourced `you` only, `EXCHANGE_DAYS` back, each side clipped, `PROMPT_EXCHANGES` inside `EXCHANGES_BYTES`), fenced as data and stored nowhere; titles alone gave it nothing to learn from. […]
  - **What the household tells it is a list in the presence store, not memory** (`tuning` in `/data/presence.json`: `answers [{id, question, answer, at, source: question|feedback|ask}]` capped at 60, `questions` waiting, `closed` and `starter` so nothing is asked twice, `rated` keys of lines already judged, `absorbed_at`): answers are the household's words, capped and never refused, shown and removable in ⚙, and read only by the reflection (`presence.tuning_answers(state)` off `tuning.answers`, `[]` until something writes it; `load` keeps the key so a read-change-write never drops it), which revises the paragraph from them. […]

## People profiles and the claude.ai import

- **A person is a profile, not a list of facts** (`panel/people.py`, `/data/.brain/people.json`, Memory › People, `/api/people*`). memory.md is about the house and the facts store is claims about things; neither said what somebody is working on, cares about, does routinely or is still working out, so nothing brAIn did could be aimed at it. […]
- **The consolidator stays memory.md's one writer and is the profiles' machine writer.** […]
- **The consolidator's answer is split by part, in whatever order the model printed them, and the profile store's lock is `atomic_write.locked`** (`output_part` in `brain-memory-consolidate.sh`, `people.change`). […]
- **A claude.ai export is read by its shape, never by a model and never as instructions** (`people.extract`, ⚙ › Sources › Your Claude account, `/api/sources/claude/import|keep|drop`). […]
- **A house's own earlier people notes are profiles, not leftovers** (`people.import_folder` / `folder_state` / `delete_folder`, `FOLDER` = `/config/.brain/people`, `POST /api/people-folder/delete`). A house may keep one Markdown file per member there, children with no Home Assistant person among them, and those files hold the household. […]
- **A Claude skill is its name and its description, never its body** (`people._skills_in_text` / `_skill_objects`). A SKILL.md anywhere in an export zip, a skill's own zip or `.skill`, a pasted or uploaded SKILL.md, or a list under a key that says skill: the front matter's `name` and `description` become one candidate (kind `skill`); the body is instructions for Claude and is never read. Pasted text that holds a skill is skills only: none of it is read as memory, the body least of all.
- **A remembered setting is checked against the setting** (#2324; `facts_store.SETTING_DOMAINS` / `stated_figures` / `setting_disagrees` / `mark_stale_settings`, `server._mark_stale_settings`, `prompt_kit.LIVE_SETTINGS`). […]
