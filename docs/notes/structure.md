# Repository structure

The file tree with one line per file.

Part of the project notes (see `CLAUDE.md` › *Where the notes are*). Read this file before changing what it covers; add a note here, not in `CLAUDE.md`.

Entries dropped from this tree, and why, are in `docs/notes/history/structure.md`.

## Repository Structure

```
BRUH-HA-Apps/
├── repository.yaml              # HA add-on repository metadata
├── SECURITY.md                  # Disclosure policy + what each add-on can reach
├── ruff.toml                    # Python lint rules (E+F; style exceptions explained)
├── brain/                       # Main add-on
│   ├── config.yaml              # HA add-on configuration manifest
│   ├── apparmor.txt             # AppArmor profile (profile name must equal the slug)
│   ├── translations/en.yaml     # Option labels + help text for the config UI
│   ├── build.yaml               # Multi-arch build config (read only by Supervisor < 2026.04; the Dockerfile's BUILD_FROM is the default)
│   ├── Dockerfile               # Container build definition
│   ├── run.sh                   # Main startup/entrypoint script (start_morph, retire_morph_addon)
│   ├── morph/                   # Morph's service (part of brAIn since 4.0; the add-on is retired)
│   │   ├── service/             # morphd.py (requests, watcher, ticks), store, gitrepo,
│   │   │                        #   generator, tell, converse, learning, rules, places (what part of
│   │   │                        #   the page a rule is about), cardcheck (a changed card, looked at as
│   │   │                        #   a phone draws it), uselog, devloop, brain, settings, ha,
│   │   │                        #   lovelace (HA dashboards kept in git), convert (dashboard.yaml → Lovelace),
│   │   │                        #   themefiles (an update to the themes, the house's values kept),
│   │   │                        #   cardrules (the check a change of the card rules asks for),
│   │   │                        #   orders (a suggestion that only reorders: both orders, and what moves),
│   │   │                        #   codemerge and codefit (the same for the house's copies of Morph's code),
│   │   │                        #   cardfiles (which elements each card file is there for),
│   │   │                        #   cardrepair (where a fault in the house's own card files is asked, and its words)
│   │   └── defaults/            # AGENTS.md, CLAUDE.md, cards/README.md, themes/morph.yaml for /config/morph
│   ├── panel/                   # The ingress panel: aiohttp server + the UI
│   │   ├── server.py            # make_app: middleware, the areas' routes, and starting the loops
│   │   ├── ui/                  # The page's script, sent as one `app.js` in the order of the numbers
│   │   │   ├── 01-base.js           # the shell mark, tooltips, helpers, the scroll lock
│   │   │   ├── 02-signin.js         # signing in to Claude, and the chips at the top
│   │   │   ├── 03-cards.js          # insight cards and their history
│   │   │   ├── 04-card-actions.js   # what a card can do, and its dialogs
│   │   │   ├── 05-settings.js       # the settings page
│   │   │   ├── 06-diagnostics.js    # diagnostics, problem reports, captured runs
│   │   │   ├── 07-devloop.js        # the development loop
│   │   │   ├── 08-doctor.js         # the deep check, the rehearsal, the Claude account
│   │   │   ├── 09-findings.js       # refining a card, and the findings list
│   │   │   ├── 10-today.js          # Today: the feed and its cards
│   │   │   ├── 11-today-more.js     # Today, continued
│   │   │   ├── 12-ideas.js          # Ideas, and the knowledge dialog
│   │   │   ├── 13-measured.js       # what the house measures, and the guide
│   │   │   ├── 14-onboarding.js     # first run, and proposals
│   │   │   ├── 15-activity.js       # the timeline
│   │   │   ├── 16-views.js          # switching views, notes, and the shell
│   │   │   ├── 17-chat.js           # the chat
│   │   │   ├── 18-chat-input.js     # pictures, the mic, and what sending does
│   │   │   ├── 19-chats.js          # the list of conversations
│   │   │   ├── 20-chat-tools.js     # the model picker, the palette, which terminal
│   │   │   ├── 21-share.js          # sharing a card, and starting the page
│   │   │   ├── 22-upkeep.js         # upkeep, notifications, plans, scheduled events
│   │   │   ├── 23-memory.js         # Memory: the document, sources, the deep review
│   │   │   ├── 24-ask-about.js      # asking about anything, and instructions
│   │   │   ├── 25-features.js       # features and the dashboard settings
│   │   │   ├── 26-people.js         # people, and bringing in what Claude knows
│   │   │   ├── 27-house-pages.js    # one page per room, system or device
│   │   │   ├── 28-notify-kinds.js   # ⚙ › Notifications › By kind: who hears which kind of message
│   │   │   ├── 29-voice-backup.js   # ⚙ › Chat & terminal › Backup voice: what speaks when an assistant's voice cannot
│   │   │   ├── 30-update-all.js     # Update all on the routine updates' card: one press, one install at a time, checked
│   │   ├── areas/               # The server itself, one file per area; each opens with what it holds
│   │   │   ├── options.py           # The add-on's effective options: one value for each setting, wherever it was edited
│   │   │   ├── jobs.py              # The job table, the work queue and the state of what is running
│   │   │   ├── cards.py             # Insight cards on disk: reading them, saving a run, its history
│   │   │   ├── common.py            # What nearly every area uses: starting a Claude run, the house's clock, request bodies, the memory inbox
│   │   │   ├── notify.py            # Notifications: who hears what, quiet hours, and a phone that stopped answering
│   │   │   ├── briefs.py            # The morning brief, and the clock and calendar words other prompts borrow
│   │   │   ├── learning.py          # What the learning loops say about themselves: rhythm, routines, one-offs
│   │   │   ├── weekly.py            # The weekly report: when it goes, what it says, and the notes a person leaves for it
│   │   │   ├── weekly_boxes.py      # What the weekly report's Boxes line reads
│   │   │   ├── requests.py          # What Home Assistant's own surfaces asked for: phone buttons, Repairs, the To-do list
│   │   │   ├── morph.py             # Morph: answers on a case, its suggestions, its Ask line, and the files it draws from
│   │   │   ├── kept_replies.py      # A reply brAIn stopped before answering: kept, read again once, Try again
│   │   │   ├── morph_feed.py        # The line typed under a card, and the feed and cases files Morph draws
│   │   │   ├── card_check.py        # What a phone would cut off or make too small on a card of the dashboard
│   │   │   ├── timed.py             # One-off requests and timed actions: do something now, and undo it later
│   │   │   ├── scheduled.py         # ⚙ › Scheduled events: everything set to happen in one row shape, and each store's own way to stop it
│   │   │   ├── healing.py           # The evening message and the overnight self-healing pass
│   │   │   ├── own_work.py          # brAIn's own list, worked one item a night
│   │   │   ├── dispatch.py          # The dispatcher: who hears a finding, on what, in what words, and the delivery ledger
│   │   │   ├── notify_learn.py      # Learning from what a person swipes away: scores, mute offers, and putting one back
│   │   │   ├── card_runs.py         # Generating a card: what the run is handed, what it answers, and what becomes of it
│   │   │   ├── fixes.py             # Fix it: the read-only plan, the run that applies it, and the check afterwards
│   │   │   ├── changes.py           # Every change is a contract: typed fixes, the change history, and undoing one
│   │   │   ├── action_gate.py       # The action gate, the tripwire and the house rules
│   │   │   ├── loops.py             # The panel's own long-lived loops: starting them, their heartbeats, and the card worker
│   │   │   ├── schedule.py          # When a card is due: what it is a function of, rate limits, the scheduler, options sync
│   │   │   ├── account.py           # The Claude sign-in: checking it, and the guided flow
│   │   │   ├── web.py               # The panel's own files and the small helpers every handler uses
│   │   │   ├── status.py            # The status payload, the status sensor's mirror, and the changelog
│   │   │   ├── insights.py          # Insight cards over HTTP: listing, running, renaming, deleting, history
│   │   │   ├── prompts.py           # A card's prompt, its feedback, and the categories a household writes
│   │   │   ├── closed_text.py       # A finished card, brief, weekly report or note, less what the household has closed
│   │   │   ├── card_mirror.py       # Cards on a Home Assistant dashboard: the /local mirror
│   │   │   ├── maintainer.py        # Home Assistant's own maintainer: tidy, upgrades, the overnight check, the house book
│   │   │   ├── on_time.py           # When each of brAIn's regular jobs last came, read off the areas that run them
│   │   │   ├── dashboards.py        # Putting a card on a dashboard
│   │   │   ├── checks.py            # House checks: running them, and offering what they find to the Resident
│   │   │   ├── signals_in.py        # Signals on their way to the Resident: safety subjects, closures, what is settled
│   │   │   ├── look_context.py      # What a first look is told about each signal: devices, history, facts, neighbours
│   │   │   ├── resident_look.py     # The Resident's tick and first look: gates, allowances, and what a look decided
│   │   │   ├── resident_cases.py    # The Resident's investigations: the run, the case it files, and standing one down
│   │   │   ├── outcomes.py          # What the Resident decided and what the household did next
│   │   │   ├── offers.py            # Offers: routines, scenes, playbooks, trials
│   │   │   ├── understanding.py     # Understanding the house: the world model, occasions and the situation
│   │   │   ├── notes.py             # Notes over the wire, and the question a note may ask
│   │   │   ├── deep_review.py       # Cameras brAIn may look at, and the deep review
│   │   │   ├── house_facts.py       # What the house measures: baselines, closures, thermal, appliances, habits
│   │   │   ├── house_pages.py       # House pages: the routes, the run, the weekly look
│   │   │   ├── doctor_runs.py       # The deep doctor and the rehearsal
│   │   │   ├── activity.py          # Activity: what changed, and what changed it
│   │   │   ├── diagnostics.py       # The diagnostics payload, problem reports and captured runs
│   │   │   ├── devloop_house.py     # The development loop's house half: its tick, verdicts, walks and streams
│   │   │   ├── devloop_api.py       # The development loop's screenshots, harness and buttons
│   │   │   ├── case_feed.py         # Cases: one feed, three endings, and Today and History built from it
│   │   │   ├── findings.py          # Findings: the list, its endings, and what an ending records
│   │   │   ├── stop_watching.py     # Stop watching, stop raising, and a sensor that does not read the room
│   │   │   ├── leave_out.py         # Leave this one out: one device off a card about several, and the way back
│   │   │   ├── todo.py              # The to-do list: work you have accepted, and checking a finding again
│   │   │   ├── proposing.py         # Proposals: accepting one, the trial, and the replay behind it
│   │   │   ├── undo.py              # Undo, muting a producer, and snoozing
│   │   │   ├── replies.py           # What a person typed under a card: read once, then routed
│   │   │   ├── knowledge.py         # Memory: the inbox, memory.md, facts, guesses, and the clean-up
│   │   │   ├── setup.py             # First-run setup and the notification settings
│   │   │   ├── card_ideas.py        # Ideas: proposed cards, on their own page
│   │   │   ├── settings_api.py      # Settings over HTTP
│   │   │   ├── health_api.py        # The health verdict and the daemons it reads
│   │   │   ├── voice.py             # Personality: how brAIn speaks, the terminal's prompt, and the feature switches
│   │   │   ├── voice_backup.py      # Backup voice: the page's question and press, passed to the integration
│   │   │   ├── presence_loop.py     # The presence loop: how the assistant grows and keeps in touch
│   │   │   ├── chat_context.py      # What the chat knows before you type: instructions, past chats, people, imports
│   │   │   ├── chat.py              # The chat: sending, streaming, pictures, handing over to the terminal
│   │   │   ├── startup.py           # Crashes, the starting gate, and the help BRUH Browser asks for
│   │   ├── actions.py           # The action miner: who or what changed something
│   │   ├── rhythm_things.py     # A script run every night, a sensor on something used every morning: one thing that says when the house settles or wakes
│   │   ├── asleep.py            # Whether the house is asleep: the alarm, then the measured night — a leaf
│   │   ├── baselines.py         # What is normal here, per entity per hour of the week
│   │   ├── weekly.py            # The week's report: gathered and capped before a model runs
│   │   ├── weekly_study.py      # The one study session a week brAIn asks for itself
│   │   ├── usage_pressure.py    # What the usage limit cost per day, and which check rows wait while the window is nearly spent
│   │   ├── synthesis.py         # The week's one thing, chosen across the week, the rank kept beside it
│   │   ├── deep_review.py       # A press that reads the whole house and files nothing
│   │   ├── energy.py            # What the house used, from HA's own energy sources
│   │   ├── appliances.py        # A machine's own power shape: idle, running, finished
│   │   ├── thermal.py           # How fast each room loses heat, and how fast it gains it
│   │   ├── shadow.py            # What an automation WOULD have done, calling nothing
│   │   ├── trials.py            # A trial: the replayed week, graded against what you did
│   │   ├── automation_writer.py # An accepted proposal, appended to automations.yaml
│   │   ├── healing.py           # Three things brAIn may fix overnight, and six refusals
│   │   ├── night_jobs.py        # What brAIn does by itself at night: the names, the next turn, and skipping one run
│   │   ├── playbooks.py         # The automation brAIn would write for a bad night
│   │   ├── proposals.py         # What could be better, and how a trial ends it
│   │   ├── routines.py          # What you do by hand, often enough to be a habit
│   │   ├── manual_ledger.py     # What somebody did by hand, and the shape of it
│   │   ├── habits.py            # One arithmetic for "the shape of when", behind three ledgers
│   │   ├── habit_lookup.py      # The join over the three ledgers for one entity (never inside habits: the ledgers import it)
│   │   ├── circular.py          # Clock arithmetic around midnight — a leaf, re-exported by rhythm
│   │   ├── facts_store.py       # Facts with provenance under memory.md: subjects, source, run, exceptions
│   │   ├── fact_words.py        # What a stored fact says: a guess as a statement, a reply under what it is about, the shapes Knowledge says differently
│   │   ├── fact_people.py       # Which person a fact is about: a name as typed, with or without its accents, to a person key
│   │   ├── fact_recall.py       # Which facts answer a question and in what order, and when each was last told to a run
│   │   ├── memory_history.py    # memory.md versions: the check, the diff, eviction, undo, the nightly self-check
│   │   ├── learning_report.py   # What each learner wrote in the last 7 days (under the Learning loop switch)
│   │   ├── machine_openers.py   # Whose run an unclaimed conversation is, by brAIn's own fixed opening words
│   │   ├── context_map.py       # What each kind of run is handed and may look up, measured (Knowledge › What brAIn brings)
│   │   ├── ideas.py             # Cards brAIn thinks this house is missing, before you agree
│   │   ├── episodes.py          # What HAPPENED, rather than every value that changed
│   │   ├── episode_words.py     # What a Timeline row calls a thing, and its states in words
│   │   ├── media_rows.py        # The Timeline's Media: one stream of changes per real player
│   │   ├── last_night.py        # Last night in one sentence: what the Timeline opens on
│   │   ├── esphome.py           # ESPHome: the device files here, the builds on the dashboard
│   │   ├── music_assistant.py   # Music Assistant: players, providers, queues, settings, over its API
│   │   ├── signals.py           # Everything worth a look, as one shape with a salience that orders
│   │   ├── eventbus.py          # Home Assistant's own event stream, ceilinged and counted
│   │   ├── resident.py          # The first look and the investigation: prompts and schemas
│   │   ├── resident_budget.py   # What the first look and the investigations may spend in a day, and on which model
│   │   ├── look_limits.py       # What a look need not be spent on, and how often things that are not urgent are looked at
│   │   ├── cases.py             # Four stores read as one list with three endings
│   │   ├── morph_order.py       # Both orders of a Morph suggestion that only reorders, checked
│   │   ├── morph_bridge.py      # What Morph reads (feed.json, cases.json) and the Ask line's files
│   │   ├── morph_service.py     # ⚙ › Dashboard's wire to Morph's service (its request folder)
│   │   ├── features.py          # ⚙ › Features: the four switches, published to features.json
│   │   ├── shell_link.py        # The shell's address for this page, and which sidebar entry shows
│   │   ├── authoring.py         # A rule in a sentence: drafted, simulated over the recorder, then offered
│   │   ├── dispatch.py          # The notify tier's timing and words, from the household's own sentence
│   │   ├── deliveries.py        # What was sent to a phone, and what happened to it
│   │   ├── notify_kinds.py      # Which phones hear which kind of message, its sound and its hours
│   │   ├── push_check.py        # Whether a push Home Assistant took was then refused, off its log
│   │   ├── notify_learn.py      # A pattern in what somebody swipes, asked as a question
│   │   ├── household.py         # Speak first: the room somebody is in, and the refusals
│   │   ├── people.py            # Memory › People: one profile per household member, the chat's speaker, the claude.ai import
│   │   ├── presence.py          # The presence loop: nightly growth notes, small touches per person, a hard budget
│   │   ├── interpret.py         # What somebody's words mean on the surface they were typed into
│   │   ├── corrections.py       # How far a correction reaches, and for how long
│   │   ├── decision_trail.py    # Why brAIn said nothing, written by the code that chose
│   │   ├── answer_ends.py       # When and why an answer that kept something quiet came to an end
│   │   ├── day_counts.py        # What the gate and the Resident counted, by the day, across restarts
│   │   ├── budget_lane.py       # Fridges, water and locks checked by rule while looks are held for budget
│   │   ├── answers.py           # A card's buttons, decided once from the case (a leaf: cases and findings read it)
│   │   ├── run_queue.py         # Every Claude run takes a seat: safety, then a press, then the timers
│   │   ├── outcomes.py          # Every Resident verdict, joined to what the household did next
│   │   ├── world_model.py       # What each device is, read once per fingerprint and checked in code
│   │   ├── situation.py         # What the house is doing right now, in one line every look reads
│   │   ├── card_figures.py      # A card's counts and hours brAIn computes from history (`figures`)
│   │   ├── occasions.py         # The next three days of weather and calendar, as facts that expire
│   │   ├── day_forecast.py      # A day's high and low, and the check that a sentence gives them as that
│   │   ├── tidy.py              # Names, rooms and aliases, proposed as one table and undone by field
│   │   ├── memory_cleanup.py    # What brAIn remembers that is wrong or useless, proposed for removal
│   │   ├── upgrades.py          # Should I update tonight — two quotes checked as substrings
│   │   ├── sre.py               # The overnight check: root causes that cite the records they rest on
│   │   ├── house_book.py        # How this house works, every sentence cited, shared by its own token
│   │   ├── house_pages.py       # One page per room, system or device, five at most; rewritten when its own sources move
│   │   ├── triage.py            # The one door every producer files through, mutes included
│   │   ├── card_ends.py         # What ends a card by itself: the state it names, and those of the reports that joined it; and what its end does to the rows held behind it
│   │   ├── chore_clear.py       # A chore whose check finds it put right, closed after two clean passes
│   │   ├── chore_devices.py     # Which devices a To Do item is about, and whether the bus has heard them since
│   │   ├── card_joins.py        # Two reports on one event as one card
│   │   ├── card_thread.py       # The conversation kept on a card, as it is stored
│   │   ├── past_answers.py      # Which later reports a Wrong still answers
│   │   ├── cited.py             # Which of the household's own words a report may quote
│   │   ├── left_out.py          # Which device was left out of which card, and what ends it
│   │   ├── known_from.py        # How brAIn knows what a report says, in a few everyday words
│   │   ├── older_words.py       # What earlier releases put in stored words, taken off when they are read
│   │   ├── automation_gap.py    # A cause in one of the house's own automations: do this now, and the change offered
│   │   ├── said_of_device.py    # What older answers already say about a device
│   │   ├── began.py             # When a reported stretch began, and drafts whose length disagrees
│   │   ├── same_look.py         # The states a look judged a row on, and the verdict a row filed again unchanged keeps
│   │   ├── settled_normal.py    # What a look found normal for one thing, kept past its row
│   │   ├── report_figures.py    # The numbers in a check's report: which thing, how many, or a reading
│   │   ├── device_fault.py      # A device's own error or problem entity, given a card when the row that carried it goes
│   │   ├── wrong_premise.py     # A row whose premise a look disproved: the rule's advice taken off it
│   │   ├── unusual_mute.py      # Whether the household said not to hear that one reading is unusual, and the sentence for it
│   │   ├── also_found.py        # Another device's own fault, found by a look sent for one thing
│   │   ├── boxes_pick.py        # The one or two boxes a weekly report names, for the days ahead
│   │   ├── closed_matters.py    # Everything the household has closed, and whether a sentence raises it again
│   │   ├── note_author.py       # Who worded the reason kept with an answer, and how a screen says so
│   │   ├── mutes.py             # Since when, by whom and why a rule was muted, how many reports it has held back, and the one question about a long mute
│   │   ├── urgency.py           # How soon a row wants reading, and which are Urgent (a leaf: notify_router re-exports it)
│   │   ├── today.py             # Today's own half: Snooze/Ignore for the tidy and update cards, and History
│   │   ├── schedule_store.py    # When brAIn last spoke, across a restart
│   │   ├── last_message.py      # The brief's and the weekly report's record: when brAIn looked, how it ended, and the last text with its own time
│   │   ├── turns.py             # The longest night and day, the first frost and the first heating: one sentence each in the brief, once a year
│   │   ├── on_time.py           # brAIn's regular jobs: how long each may stay away, and what is said when one does
│   │   ├── finding_requests.py  # An answer given in HA, on its way to the one store
│   │   ├── extract_requests.py  # The memory passes the Stop hook could not sign in, run by the panel
│   │   ├── unfix.py             # A fix put back: the journal reverted, the calls listed
│   │   ├── timed_actions.py     # Something to do once, on a timer: the steps, the store and what each ending means
│   │   ├── timed_tries.py       # When a timed step is tried again: did it land, was it touched since, is twice harmless
│   │   ├── voice_mic.py         # The phone's mic for Claude Code's /voice: page in, arecord stand-in out
│   │   ├── chat_pictures.py     # Pictures attached to a chat message: kept by hash, sent as image blocks
│   │   ├── dictation.py         # The chat's mic: recorded speech to the house's Assist speech-to-text, words back to the box
│   │   ├── ownership.py         # Hand config files (every mapped tree) to the claude user — loopback route, checks, the sweep
│   │   ├── permission_mode.py   # "Let brAIn act without asking": the word the terminal reads, and the sessions that kept an old one
│   │   ├── plan_ops.py          # A fix as typed steps: six ops, checked in code, written out for the card
│   │   ├── old_statistics.py    # Once a month: statistics nothing uses and meters whose history jumped, one card, its clean-up
│   │   ├── typed_fix.py         # The steps the panel makes itself, with no model and no shell
│   │   ├── interventions.py     # Every fix looked at again after a day, a week and a month
│   │   ├── consequence.py       # What an action would reach, worked out from the registries
│   │   ├── gate.py              # Allow, ask or deny, from the person's words and nothing brAIn read
│   │   ├── security.py          # The tripwire: an entity nothing should touch, and the card when something does
│   │   ├── house_rules.py       # A person's standing limits, compiled once, only ever tighter
│   │   ├── camera_policy.py     # Which cameras, how often, and only for a trip
│   │   ├── health.py            # Is brAIn working — one verdict, and the sentence for it
│   │   ├── house_tools.py       # Whether the chat, voice, tasks and cards have the HA tools, asked for free
│   │   ├── doctor.py            # `--deep`: every face, one real round trip each
│   │   ├── rehearsal.py         # `--rehearse`: planted defects, on the house this is
│   │   ├── capture.py           # What the analyst was sent, and the ending that grades it
│   │   ├── shadow_findings.py   # A check that runs and reaches nobody, until its numbers say
│   │   ├── scoring.py           # Precision and recall against labels — one implementation
│   │   ├── devloop/             # Opt-in: streams of evidence as issues in a private repo (DEVLOOP.md)
│   │   │                        #   passing.py: what a fault has to do to be filed when it may only be a moment
│   │   ├── checks/              # House checks: findings that cost nothing (snapshot → rules)
│   │   │                        #   automations, devices, registry, system, dashboards, forecasts,
│   │   │                        #   baseline, thermal, network, safety, security, chores, coverage, …
│   │   │                        #   _gone.py: when something went away; _gone_words.py: what its card says; _blank.py: calculated readings that went blank together; _unusual.py: the words and grouping of readings outside their usual range; tanks.py: a night vacuum with its water tank low
│   │   ├── data_upkeep.py       # brAIn's own folder, once a day: leftovers removed, sizes measured, a backup's parts read
│   │   ├── journal.py           # One line per Claude run / checks pass, with a fixed outcome vocabulary
│   │   ├── chat_session.py      # Live `claude` stream-json sessions, as events; the registry; the endings a discussion can offer as buttons
│   │   ├── engine.py            # How Claude is invoked (argv, env, credential, job → model/effort/schema)
│   │   ├── signin_text.py       # The sign-in link, token and refusal, read off what Claude Code prints
│   │   ├── model_plan.py        # Which model does which job: Haiku looks, Sonnet thinks, Opus acts, Fable is a press
│   │   ├── app.js / style.css / index.html / docs.js  # The whole UI
│   │   ├── theme.js             # Which shade the page is drawn in, set in <head> before the first paint
│   │   ├── house_ui.py / house-layer.js  # The house's own layer over the page (/config/.brain/ui); a version that breaks the page is undone automatically
│   │   ├── run_sources.py       # Which face started a conversation, and who asked by voice (session-id ledger)
│   │   ├── conversation_digest.py # Digests of a person's past chat/terminal conversations, and the search over them and what was asked by voice (code-built)
│   │   ├── todo_store.py        # Work you accepted — a list that outlives the card
│   │   ├── undo_store.py        # Short-lived, in-memory: what the toast's Undo reverses
│   │   ├── notes_store.py       # brAIn's notes (the weekly report and others), read in Insights › Notes
│   │   ├── backlog.py           # brAIn's own list: open proposals and unfinished chat requests, one worked a night, and what waits elsewhere
│   │   └── *_store.py           # settings, findings, knowledge, prompt, usage, feedback
│   ├── ha-mcp-server/           # MCP server for HA API access
│   │   ├── ha_mcp_server.py     # Python MCP server (stdio-based)
│   │   ├── addon_tools.py       # The sibling add-ons' tools: their text, and the call each one turns into
│   │   ├── igor_tools.py        # Igor's tools: its app's API, names, settings, panels, and what a panel may newly reach
│   │   ├── igor_looks.py        # Igor's faces, themes and sounds, and igor_undo
│   │   └── igor_kept.py         # The journal igor_undo takes changes back from, and sounds made out of notes
│   ├── scripts/                 # Shell scripts and tools
│   │   ├── seeds/               # Fixed texts run.sh writes out: the first memory.md, the claude user's shell profile, /learn and /memory
│   │   ├── ha-reload.sh         # Config reload CLI tool
│   │   ├── ha-log.sh            # Log viewer CLI tool
│   │   ├── ha-context-gen.sh    # CLAUDE.md context generator
│   │   ├── brain.sh / ha.sh     # The two CLI dispatchers everything else hangs off
│   │   ├── brain-memory.sh / brain-ask.sh / brain-undo.sh  # brain subcommands
│   │   ├── brain-edit-snapshot.py    # PreToolUse + PostToolUse hook: hand back an unwritable file, snapshot before Claude edits and as it left it
│   │   ├── brain-arecord.py     # `arecord` for Claude Code's /voice: the phone's mic, via the panel
│   │   ├── brain_own.py         # `brain own` and both hooks' ask: make a config file writable, no sudo
│   │   ├── brain-action-gate.py      # PreToolUse hook: an acting call, asked of the gate
│   │   ├── brain_own_options.py # Whether a shell command writes brAIn's own app options, for the action gate
│   │   ├── brain_shell.py       # What a shell command line runs, read from its text, for the hooks
│   │   ├── brain-memory-extract.py   # Stop hook: what a person taught the terminal or chat, into the inbox
│   │   ├── brain_exposed.py     # What HA exposes to Assist, for the voice map and the MCP gate
│   │   ├── brain_voice_context.py    # The voice prompt, what each turn is told and reading a kept turn back, for both voice paths
│   │   ├── brain_voice_later.py # A voice conversation's file between turns, and an answer handed to the panel late
│   │   ├── brain_voice_steps.py # What a voice turn did, read off the CLI's events and said in plain words
│   │   ├── brain_voice_names.py # The household's names, for the voice prompt
│   │   ├── brain_ledger.py      # The action ledger's file: every writer and reader of it goes through here
│   │   ├── brain_outside.py     # How warm it is outside, by the dashboard's rule, beside a read of a weather entity
│   │   ├── brain_reach.py       # What a script, scene, automation or group acts on, for the MCP server and the panel
│   │   ├── brain_bambu_files.py # The Bambu library with each file's print time and weight, for the MCP server
│   │   ├── brain_reading_age.py # A reading nothing has updated for over a day says so, for the MCP server
│   │   ├── brain_secret_file.py # A token root shares with Home Assistant through /config/.brain, 0600
│   │   ├── brain-memory-consolidate.sh / brain-study-watcher.sh  # background passes
│   │   ├── brain-as-claude.sh   # One pass of a root daemon, as the claude user with the current sign-in
│   │   ├── brain-run-source.sh  # Sourced, not run: claim a session id for a face
│   │   ├── brain-mcp-scope.sh   # Sourced, not run: keeps a background run to brAIn's own MCP server
│   │   ├── brain-permissions.sh # Sourced, not run: whether a terminal session starting now may act without asking
│   │   ├── brain-memory-lock.sh # Sourced, not run: the one flock the hypothesis queue's writers share
│   │   ├── ha-addon.sh / ha-entity.sh / ha-service.sh / ha-notify.sh / ha-share.sh  # HA helper CLIs
│   │   ├── ha-yaml-check.sh     # YAML validation CLI
│   │   ├── brain-learn.sh       # Study session: facts → memory inbox, problems → findings inbox
│   │   ├── ha-selftest.sh       # In-situ end-to-end diagnostic (MCP, auth, listeners); --json
│   │   ├── brain-check.sh       # `brain check`: run the house checks through the panel API
│   │   ├── brain-doctor-deep.sh # `brain doctor --deep` / `--rehearse`: the costed checks
│   │   ├── brain-weekly.sh      # `brain weekly`: the week's numbers, and send one now
│   │   ├── brain-note.sh        # `brain note`: leave a note in Insights › Notes through the panel's API
│   │   ├── brain-report.sh      # `brain report`: redacted diagnostics bundle for a bug report
│   │   ├── usage-limits-tracker.py   # Background Anthropic usage-limits daemon
│   │   ├── build-mobile-index.py     # Splices mobile UI into ttyd's HTML at startup
│   │   ├── brain-menu.sh        # Enhanced session picker (tmux windows, the chat terminal's directory)
│   │   ├── brain-auth-helper.sh # Auth workaround helper (when clipboard paste does not work)
│   │   ├── health-check.sh      # Startup diagnostics
│   │   ├── persist-install.sh   # Persistent package manager
│   │   ├── ha-api-examples.sh   # API usage examples
│   │   └── tmux.conf            # tmux configuration
│   ├── ttyd-assets/             # Mobile toolbar + iOS fixes injected into ttyd
│   │   └── inject.html          # Toolbar, swipe-scroll, OSC-52 copy, dictation fix
│   ├── integrations/            # HA integrations (add-on side)
│   │   ├── assist-worker-pool.py  # Fast mode: pre-warmed persistent Claude workers (default)
│   │   ├── assist-listener.sh   # Classic conversation listener (assist_fast_mode: false)
│   │   └── automation-listener.sh # Task request file watcher; liveness mark in /config/.brain/cache/automation_listener.json
│   └── custom_components/       # HA custom integration (deployed at runtime)
│       └── brain/
│           ├── morph/           # Morph's panel half: the shell panel (frontend/shell.js), the
│           │                    #   websocket API (morph/*, brain/shell), static views, frontend/;
│           │                    #   lovelace.py (HA dashboards: mirror, apply, Morph this dashboard),
│           │                    #   cardtypes.py (types/ for the browser), themes.py (themes/ into HA),
│           │                    #   eyes.py (morph/eyes: brAIn's screenshots sign in to HA's frontend),
│           │                    #   came_back.py (what only lost its connection, and since when it was so),
│           │                    #   scene_sets.py (what each of Home Assistant's own scenes sets),
│           │                    #   frontend/morph-ha.js (on every HA page: morph-cards, morph-types,
│           │                    #   brain-layer, morph-features, morph-view-layer);
│           │                    #   frontend/house-cards.js (the `hass` a house's own card is handed)
│           ├── __init__.py      # Integration setup + service registration
│           ├── manifest.json    # HA integration metadata
│           ├── config_flow.py   # UI config flow
│           ├── conversation.py  # ConversationEntity for Assist
│           ├── tts.py           # A voice with a backup: one text-to-speech engine that speaks through two
│           ├── voice_backup.py  # Which Assist pipelines have a backup voice, and putting one on or off
│           ├── entity_id_change.py # What still names an old entity id, and HomeKit lists carried over
│           ├── power_tools.py   # BRUH Power Tools: 91 registry admin services (from Spook, MIT)
│           ├── sensor.py        # Anthropic usage-limit sensors
│           ├── addon_address.py # Where the add-on is, from the Supervisor: the host bridge.py and connector.py send to
│           ├── bridge.py        # File-based IPC with the add-on
│           ├── cooking_restart.py # Repairs: BRUH Cooking's update waits on a restart
│           ├── repairs.py       # "Restart required" repair flow
│           ├── fingerprint.py   # The code's fingerprint: a restart only when it moved (every integration's copy)
│           ├── todo.py          # todo.brain: the open findings, as HA's own to-do items
│           ├── ai_task.py       # brAIn as HA's AI Task entity, read-only and validated twice
│           ├── llm_api.py       # brAIn's measurements, for other agents, through HA's LLM API
│           ├── requests.py      # An ending given in HA, dropped for the add-on to apply
│           ├── notify_kinds.py  # brain.notify: a message sent by its kind
│           ├── diagnostics.py   # Download-diagnostics: the add-on's published bundle
│           ├── const.py         # Constants
│           ├── services.yaml    # Service definitions
│           ├── strings.json     # UI strings
│           ├── icons.json       # Entity/service icons
│           └── translations/en.json
├── bruh-minecraft-server/       # Minecraft Java server, world git, add-on browser (panel/addons.py);
│                                #   sight/ (BRUH Sight plugin); custom_components/bruh_minecraft/
├── bright/                      # Music-driven light shows: panel/ (analyzer/, director/, lifx/, playback/),
│                                #   custom_components/bright/ (docs/notes/bright.md)
├── bruh-bambu-studio/           # Bambu Studio over noVNC + LAN printers: panel/bambu/, panel/vnc_bridge.py,
│                                #   cad/, custom_components/bruh_bambu/ (docs/notes/bambu.md)
├── bruh-garden/                    # BRUH Garden Next.js app on SQLite: app/, gateway/ (base path, proxy),
│                                #   custom_components/bruh_garden/
├── bruh-print/                  # DYMO LabelWriter add-on
│   ├── config.yaml              # `usb: true` is the permission this add-on exists for
│   ├── apparmor.txt             # Names /dev/bus/usb explicitly, not just via `file,`
│   ├── run.sh                   # Panel as root (USB nodes), bridge as UID 1000
│   ├── panel/
│   │   ├── server.py            # Routes; one refusal (stock vs roll), everything else a note
│   │   ├── calibration.py       # Four coordinates off one printed grid -> the printable rectangle,
│   │   │                        #   plus the four bands a person asks to keep clear
│   │   ├── history.js           # The History tab (loaded before app.js)
│   │   ├── history_rows.py      # Which prints are the same label, and which can take today's date
│   │   ├── dymo/                # protocol.py (the bytes), printers.py (what a model can do),
│   │   │                        #   usb_link.py (getting them there, and saying why when not)
│   │   ├── render/              # label.py (the document), image.py (the one renderer),
│   │   │                        #   barcode.py (Code 128 + QR as modules), quick.py (autofit),
│   │   │                        #   fonts.py
│   │   ├── stores/              # stock (the catalog), loaded (what is in the printer),
│   │   │                        #   templates, history, settings
│   │   └── index.html / app.js / style.css
│   ├── integrations/ha-bridge.py
│   ├── custom_components/bruh_print/
│   └── lovelace/bruh-print-card.js
├── bruh-task-manager/           # CPU and memory per app (Level 1) and per process (Level 2)
│   ├── config.yaml              # host_pid (only with Protection mode off), manager role
│   ├── apparmor.txt             # /proc read, signals sent, other processes' secrets denied
│   ├── panel/                   # procs (the /proc reader), apps (Supervisor stats + actions),
│   │                            #   policy + ending (End process), settings (Level 2 status),
│   │                            #   runaway, machine, server, and the page
│   └── custom_components/bruh_task_manager/  # sensors + the runaway binary sensor
├── bruh-cooking/                # Breville+/Sage cooking appliances; requires brAIn (GPL-3.0)
│   ├── run.sh                   # require brAIn, deploy bruh_cooking, discovery, watch
│   ├── custom_components/bruh_cooking/  # from kedube/ha-breville-cooking, renamed; services.py
│   │                            #   is what brAIn calls (get_status, start, stop, …)
│   ├── frontend/                # the sidebar panel's Lit/TypeScript source (built bundle is
│   │                            #   committed under custom_components/bruh_cooking/frontend/)
│   ├── tests/                   # the integration's own suite, against a real Home Assistant
│   └── docs/api.md              # the Breville cloud protocol
├── bruh-browser/                # brAIn's hands on the web: Chrome + Claude in Chrome; requires brAIn
│   ├── Dockerfile               # Debian, amd64: Google Chrome .deb, Claude Code (npm), Xvfb/x11vnc/noVNC
│   ├── chrome-policy.json       # managed policy: force-install the extension, no remote debugging
│   ├── run.sh                   # require brAIn, /data, the API token, the screen, the panel
│   └── panel/                   # server (routes, ingress/token guard), tasks (queue, approval),
│                                #   runner (the one-errand seam), purchase_hook (spending guard),
│                                #   browser (Chrome + the sign-in xterm), browsers (which Claude in Chrome), setup_state, profiles (shopping profile per store), system_prompt.md
├── bruh-twinkly/                # Calm looks for Twinkly lights, written into the lights' memory
│   ├── config.yaml              # no host network; hassio_api for /network/info (the scan)
│   ├── panel/                   # effects (numpy engine: styles, seamless loops, encode),
│   │                            #   compose (looks described in layers), looks (40 built-in + the
│   │                            #   user's), captions (a look's tag and line, worked out when shown),
│   │                            #   old_lines (the lines 0.1.18 and earlier stored; never changes),
│   │                            #   twinkly (the local API client:
│   │                            #   HTTP + UDP real time), trees (registry, play/upload, managed
│   │                            #   memory, live preview), discovery (gestalt sweep), store, server
│   └── custom_components/bruh_twinkly/  # a light + a look select per set of lights; services
├── bruh-cast/                   # Home Assistant's dashboards on any screen
│   ├── config.yaml              # ports 9555 (Echo Shows) and 8112 (browsers); the panel is ingress only
│   ├── panel/                   # chrome (one Chromium over a pipe), page.js (what runs in every page),
│   │                            #   view (one page for one screen), frames (what changed, packed), slide (a page the screen moves),
│   │                            #   noise + devices (the Echo Show's channel), viewer.html/js (a browser
│   │                            #   screen), house (Home Assistant and the Supervisor), screens (who is
│   │                            #   known, what each shows, pairing), store, server (routes, guard), app.js,
│   │                            #   rooms (what a room holds and may do), controls (screens of room controls, the
│   │                            #   program's download), layout + layouts (how a room looks: the file, its history,
│   │                            #   pictures; layout_guide.md is the format), line (one open websocket to Core), controls.js
│   ├── controls/                # Go: the room controls a TECHO5 device runs. surface (drawing, touch, clicks),
│   │                            #   screen (DRM, framebuffer, an app's socket), cast (the link), cmd/roomcontrols,
│   │                            #   cmd/drawroom (a layout's picture, on this machine)
│   └── custom_components/bruh_cast/  # the sign-in the pages use, a dashboard select per screen, services,
│                                #   door (the room controls' download, where TECHO5 refuses the app's port)
├── bruh-books/                  # The family's bookshelf: video storybooks, picture books, novels
│   ├── config.yaml              # ingress AND a published port (8109); media mapped; no Supervisor API
│   └── panel/                   # server (routes, who may manage, upload in pieces, the inbox),
│                                #   library (one folder per book, progress), ingest (file -> book),
│                                #   pagebreaks (a video's page turns, numpy),
│                                #   pictureframe (the painting inside a video's frame, numpy), texts (EPUB/Markdown,
│                                #   cleaned), app.js (shelf), readers.js (video/pages/novel), manage.js
├── boxes/                       # The household's projects and to-dos, in a SQLite file in /data
│   ├── config.yaml              # ingress for every user (panel_admin: false); backup: cold
│   ├── panel/                   # store (every rule and the undo journal), dates (the house's day,
│   │                            #   repeats), importer (CSV/JSON in and out), server (routes, guard),
│   │                            #   app.js (list, calendar, totals, dialogs, dragging)
│   └── custom_components/boxes/ # todo, calendar, sensors, actions, events; frontend/boxes-cards.js
├── bruh-photos/                 # Shared albums, kept in Home Assistant's media folder
│   ├── config.yaml              # ingress only; media and config mapped; hassio_api for discovery alone
│   ├── panel/                   # sources (Google Photos and iCloud, read from their public pages),
│   │                            #   sync (albums, folders, what may be removed, the schedule's due list),
│   │                            #   store, server (routes, guard, small pictures), app.js
│   └── custom_components/bruh_photos/  # per album: photo count, last sync, sync problem, Sync now; services.py: the page's actions
├── tests/                       # Only what must never break (~350 tests); run by check.py
│   ├── test_*.py                # Action gate, protected entities, tripwire, house rules, camera
│   │                            #   policy, service gates, redaction, Minecraft hashes, devloop gates
│   ├── corpus/                  # Houses and what was true of them — the frozen entries,
│   │                            #   the schema, score.py, and replay.py (replay.yml, on demand)
│   ├── manual/                  # Hand tools, not gates: demo panels, measure-*.mjs
│   └── realha/                  # Morph in a REAL Home Assistant: ha_rig.py (start, onboard),
│                                #   check-morph.mjs (Playwright checks); a hand tool, in no workflow
├── .github/scripts/check.py     # Everything CI's Checks job runs, in one command
├── .github/scripts/devloop_guard.py  # What a devloop PR may not do; always run from base
├── .claude/skills/fix-from-house/    # The cloud half of the devloop: SKILL.md, lessons.json,
│                                #   scripts/ (verdicts computed in code), evals/
├── docs/design/                 # The roadmap pages the checks and capabilities are built against
├── docs/notes/                  # These notes, one file per area; history/ holds what each cost to learn
├── branding/ / brands/          # Brand sources per add-on; the integrations' brand images (docs/notes/branding.md)
├── .gitignore
├── LICENSE
├── README.md
└── CLAUDE.md                    # Project instructions loaded every turn; the map of these notes
```
