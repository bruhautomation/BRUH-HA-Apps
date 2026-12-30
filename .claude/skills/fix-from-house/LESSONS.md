# What the development loop has learned

<!-- Rendered from lessons.json by scripts/lessons.py. Do not edit:
     change lessons.json, then run `python3 scripts/lessons.py render --write`. -->

Last retro: 2026-12-30
Last UX audit: 2026-12-24
Last notes consolidation: 2026-12-18
Last ablation: 2026-12-02

The fixer reads this index at the start of every run. Each line is one
lesson: its id, how it is held (a guard rule, a test, a hook, or only
`prose`), and the rule. The evidence behind each is in `lessons.json`.
The run record and the loop's health are `runs.jsonl` in the reports
repository (`scripts/runs_record.py render`), not this file.

## Lessons

- `2026-10-07-display-beats-hidden` (prose): A `display` set on a class beats the `[hidden]` attribute: when a container is toggled with `hidden`, check its class does not set `display`.
- `2026-10-07-notes-are-the-record` (prose): Most fixes are an existing bullet in `docs/notes/` applied in a new place: search the notes for the area before writing a fix.
- `2026-10-09-addcleanup-order` (prose): Register `addCleanup` with the original BEFORE replacing a module function, or the cleanup restores the fake and leaks into a later class.
- `2026-10-10-local-only-failure` (prose): Check a local-only failure against `main` (and run the file alone) before chasing it: stray files under `/config/.brain` or `/data` from an earlier test break later ones.
- `2026-10-12-pkill-kills-the-shell` (prose): Never `pkill -f <pattern>` in the same Bash command as anything else, and never kill a process you did not start.
- `2026-10-13-guard-after-commit` (prose): Run `devloop_guard.py` after committing: it reads committed changes only, so a dirty tree reads as ok.
- `2026-10-13-morph-old-static` (prose): A Morph panel serving `/morph_static/<older version>/` is Home Assistant still running the old integration: a restart is pending, not a Morph bug.
- `2026-10-18-node-down` (prose): A hung or cancelled CI job is read from its log for a runner shutdown and re-run once before looking for a code cause.
- `2026-10-18-older-release-reports` (prose): Read the release a report was filed against (the block's `release`) before fixing: a report a later release already fixed is closed as a duplicate of the fixing issue.
- `2026-10-18-squash-commit-message` (prose): Always pass `commit_title` and `commit_message` to `merge_pull_request`: without them the squash message carries every commit, including dropped ones.
- `2026-10-18-tests-changed-to-pass` (guard:grader): Never make a fix pass by changing an existing test: `tests/*.py` is a grader path the guard refuses on a devloop branch; when a pinned assertion contradicts the fix, decline the issue naming the test's path:line.
- `2026-10-23-codeql-after-merge` (prose): CodeQL comments land after a PR merged: check the last merged PR's threads at the start of each batch, and grep new tests for import styles CodeQL flags.
- `2026-10-23-merge-after-squash` (prose): After a squash merge, merging `main` into a follow-up branch conflicts on its own earlier changes: take the branch's side and confirm `git diff origin/main` shows only new work.
- `2026-10-23-no-new-skip` (prose): A test that depends on optional data (zoneinfo) gets a fallback that keeps it running, never a new skip: the monitor flags a new skip marker.
- `2026-10-24-labels-replace` (prose): `issue_write` with `labels` REPLACES every label: close by POSTing the comment, POSTing the label, then PATCHing `state=closed`.
- `2026-10-24-manifest-dependencies` (guard:version-only): Reach an optional HA component through `power_tools._component` rather than adding it to `manifest.json`: the guard lets only the version line change, and hassfest refuses a URL in strings.
- `2026-10-24-tool-list-conflicts` (prose): Batches that add MCP tools conflict on the `TOOLS` list in `ha_mcp_server.py` and the documented count: merge both sides, re-add a whole `TOOLS` entry, and recount by hand.
- `2026-10-27-wait-for-background-jobs` (prose): A test that starts a background job waits for it (an Event set in a `finally`) before tearDown removes its directory.
- `2026-10-27-worktree-hygiene` (prose): Subagents in parallel worktrees never `git stash` (a WIP commit instead) and never kill processes they did not start.
- `2026-10-28-fixed-clock-tests` (prose): A test that files at a fixed time reads back at that same clock, never the real one.
- `2026-10-28-read-the-refusal` (prose): Before assuming a permission gap, read the refusal's wording and the prompts: the tool may never have been missing.
- `2026-10-28-semantic-merge` (prose): Two prepared batches that rewrote the same sentences or the same listener merge both intents (the batch's own subagent does it), then bump and add the CHANGELOG entry.
- `2026-10-29-additive-layer` (prose): An owner request that asks for a permission usually has a part that needs none; the additive `/config/.brain/ui/house.css`/`house.js` layer answered 'I can't change my own header'.
- `2026-11-03-agent-load` (prose): With several fixer agents at once, each runs only `check.py` and the guard on its own branch; CI is the gate, and a local failure under load is checked against main first.
- `2026-11-03-dependabot-majors` (prose): A Dependabot major bump can ride a devloop PR after it is tested (a local build; `npm update <pkg> --package-lock-only` within the parent's range), with the add-on's version bump.
- `2026-11-03-two-addon-pr` (prose): A PR that touches two add-ons bumps both versions and keeps both CHANGELOG sections when the next batch conflicts.
- `2026-11-03-version-is-many-places` (prose): Run `python3 .github/scripts/check.py --base origin/main` (its bump stage) and grep the old version across the add-on before pushing a bump: BRUH Garden and BRUH Print pin it in several files.
- `2026-11-04-hassfest-service-text` (prose): Write service help text without angle brackets or colons, and parse services.yaml with yaml.safe_load before pushing.
- `2026-11-04-sibling-service-first` (prose): A batch that needs a sibling add-on's new service is split: the add-on's half ships first as its own PR and version, then brAIn's half, which treats the service as optional for an older add-on.
- `2026-11-04-three-subagents-max` (prose): Run at most three subagents at a time on a 4-CPU container; read a local failure that also fails on main against main and let CI be the gate.
- `2026-11-12-revert-after-suite-cut` (prose): Reverting a PR whose tests were later deleted: keep them deleted, and check that git diff <sha>^ HEAD over the code files is empty.
- `2026-11-12-unattributed-canary-revert` (prose): An unattributed canary signal reverts the whole release, even a fix the owner confirmed: fix a recurring fault on its own before shipping on top of it, and say in the decline how to re-apply the reverted change.
- `2026-11-24-answers-reach-shared-readers` (prose): An owner's answer about a device must reach the shared readers (known_faulty, the overnight check's set-aside, mesh records), not only the producer it was given to; a 'until it changes' hold needs a count or it loops.
- `2026-11-24-attributes-from-typed-fields` (prose): A state attribute describing household activity is built from typed fields, carries a clock time rather than 'for N minutes', and takes at most one short shape-checked string from model output.
- `2026-11-24-dedupe-key-is-text` (prose): A check finding's stored text is its dedupe key: change what the household sees through headline/display fields, never the stored text, or every answered finding comes back.
- `2026-11-24-hold-reason-not-carried` (prose): A held row's triage reason survives a trip back to the look: any path that later shows the row must not carry the hold's reason forward.
- `2026-11-24-merge-gate-current-verdict` (prose): merge_gate.py keeps the first verdict per reviewer: after a second round pass each reviewer's current verdict only, and post both rounds on the PR.
- `2026-11-24-one-reader-ask-and-drop` (prose): When two rules judge the same claim in model prose (ask it, or drop it), give them one shared reader, and key the owner's Wrong on the entity, not on the words or the producer.
- `2026-11-24-plain-words-every-surface` (prose): A plain-words or one-name rule written for findings must be checked on every surface the household reads: insight cards (_insights_listing) and the HA mirror are separate paths.
- `2026-11-24-redo-from-main` (prose): Build a redo branch from origin/main and cherry-pick the redo commit; never merge main into a branch that carries its own revert commits, because the merge takes main's squashed revert and silently drops the redo.
- `2026-11-24-scrub-example-names` (prose): Before pushing, grep the diff for device names and figures from the reports (fixers reuse them in comments, notes and the CHANGELOG) and replace them with generic ones; leave older text that already holds them alone.
- `2026-11-24-time-bound-rows-expire` (prose): A check skipped for missing data never clears its own rows: a warning tied to a time carries its own valid-until, and a safety check (freeze) never does.
- `2026-11-24-touch-follows-width` (prose): Touch-target rules follow width as well as pointer:coarse: the house's walkthrough at 390px can run with a fine pointer; check a padded hit area with a hit test, since a ::before inside a horizontal scroller is clipped.
- `2026-11-24-wrapped-bold-rules` (prose): A regex reading markdown bold on one line silently drops a bold sentence that wraps; card_rules missed three contract rules this way.
- `2026-12-02-answers-need-readers` (prose): An answer or exception written for one producer needs a reader on that producer's own filing path; check every producer the write covers, and do not drop the old snooze until the new reader exists.
- `2026-12-02-duplicate-defs` (prose): Grep for 'def <name>(' before adding a helper to a large module: a second module-level def silently replaces the first for every caller, and ruff misses it when the name is used in between.
- `2026-12-02-error-words-first` (prose): Read an error's own words before the log lines around it: a fault whose text is a Python exception is a code bug until shown otherwise, whatever the neighbouring lines say about the network.
- `2026-12-02-reviewer-premise` (prose): Check a reviewer's 'worse than main' against main itself (git show origin/main:<path>), not against an earlier round of the same branch.
- `2026-12-02-rewrite-whitelist` (prose): A rewrite of free text shown to the household (durations, clock times, restated sentences) whitelists the one shape it means to change and leaves everything else as written; probe it with rates, ratios, durations and one-word verdicts before review.
- `2026-12-14-dev-deps-first` (prose): If check.py's tests stage fails at collection with a missing module, install tests/requirements-dev.txt first: a scheduled session may start without the SessionStart hook having run.
- `2026-12-14-revert-newest-first` (prose): Revert an unattributed release's PRs newest first: in merge order the first revert conflicts on files the later PRs changed, newest first each applies cleanly.
- `2026-12-21-decline-waits-on-another` (prose): A decline whose plan waits on another issue being fixed is re-read when that issue ends another way: if the precondition can no longer happen, the report is drained again rather than left parked.
- `2026-12-21-scratch-outside-repo` (prose): A fixer's brief says where scratch goes: probes, screenshot helpers and repro scripts only in the session scratchpad, never in the repository, under tests/ or named *test*, and pytest runs with no -p/-k/--deselect flag.
- `2026-12-25-corrections-in-done-when` (prose): A correction that changes what must be true (an owner's answer, an issue taken out) is written into the done_when the reviewer gets, as well as the fixer's brief. Nothing else is added to the reviewer's prompt, and the bar stays as SKILL.md words it.
- `2026-12-25-nounset-local` (prose): In a script that runs with nounset, give every 'local' a value where it is declared: reading one that has none ends the subshell, the log gets only an 'unbound variable' line, and whoever asked gets no answer.
- `2026-12-25-older-stored-text` (prose): A fix to text brAIn composes is also run on text older releases stored: old rows, to-dos and History keep the old wording and the old marks.
- `2026-12-25-words-only-keep` (prose): On a card listing several devices, typed words may only keep a device listed; leaving one out needs a press or a typed field there, because every list of words, of refusals or of doubts, misses some.
- `2026-12-30-compare-pesticide-by-actives` (prose): Match a product label by its name and its active ingredients together, and never by brand: two products of one brand can hold different actives.
- `2026-12-30-door-that-read-open-is-named` (prose): A fix that quiets a repeat or a glitch names what it folded when that is a door, a lock, water or smoke: quiet is never silent about safety.
- `2026-12-30-first-state-after-outage` (prose): The first state a device reports after an outage is not evidence that it moved, and a stamp right after a start is the start: judge both by what the history says before and where the state settles.
- `2026-12-30-house-card-needs-code` (prose): grep Morph for a report's quoted words first: where the card is the house's own, the fix is a bold rule in `brain/morph/defaults/AGENTS.md` with short code to copy, because a rule in words alone did not hold.
- `2026-12-30-missing-value-is-not-fine` (prose): A value nobody reported is said as not known: never as fine, never as the last value, never as a name.
- `2026-12-30-named-cause-is-not-any-member` (prose): What a screen SAYS about a scene, a group or a card with several things in it is worked out from all of its members, never from any one, and its key is never built from the members' names. Safety is the other way round: one protected member still refuses the whole call.
- `2026-12-30-quote-once` (prose): Text that is shown as a quote is stored as fields (who, what, about what) and quoted once when it is shown; a sentence that already holds quotes is never wrapped in another pair.
- `2026-12-30-request-cache-loops` (prose): A cache keyed by a changing stamp drops its entry when the stamp moves and asks once for the new one, or every redraw asks again.
- `2026-12-30-reviewer-posts-nothing` (prose): The standing brief file every subagent reads first says to post nothing anywhere; it goes there, not among the things a reviewer's prompt holds. In a project thread a subagent can see the tools that write to the owner.
- `2026-12-30-state-the-single-line` (prose): When a done_when says 'at most one', the brief for the fix says which row that is in every surrounding case (a restart, a burst), before the first review.

21 retired lesson(s) are kept in `lessons.json`.
