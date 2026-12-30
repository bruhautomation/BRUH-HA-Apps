# The development loop

brAIn learns a house. This is the loop that lets brAIn **learn about itself**:
it uses the add-on the way its owner does, notices what is broken, awkward or
missing, and turns that into evidence a fix can be built from. It is opt-in,
off by default, and documented to users in [`brain/DEVLOOP.md`](../../brain/DEVLOOP.md).

```
  the house (add-on)               private repo            Routine (this repo)
  ──────────────────               ────────────            ───────────────────
  streams ── sweep, alias ──►  one issue per finding ──►  failing test → fix → PR
     ▲                                                          │
     └──── "not seen since 2.18.0" / "still happening" ◄── release ships
```

## Principles

1. **Every stream is its own switch**, under one master switch. A stream is a
   kind of evidence with its own privacy cost and its own spend: fault rows cost
   nothing, a screenshot shows a home, a code audit spends Claude runs. Someone
   may want the first and never the third. `devloop.STREAMS` lists only streams
   that are built, so the panel never shows a switch that does nothing.
2. **One finding, one issue, for its whole life.** Fingerprints are computed over
   the raw text with digits folded, so a renamed light or a changing count never
   splits one finding into two issues. A hidden marker in the body
   (`<!-- brain-devloop-fp: … -->`) finds the issue again after a reinstall.
3. **Aliased before it leaves, reviewed before the first send.** Entity ids,
   names and rooms get stable aliases (`devloop/aliases.py`); credentials are
   scrubbed. Review is on by default, and the preview is built by the same
   function the sender calls.
4. **Follow-ups say only when.** *Not seen since*, *Back again*, *Still happening
   on x.y.z*. These close the loop: a fix is judged by whether the fingerprint
   stopped on the house that reported it. "Not seen" is claimed only by a stream
   that is on and looked; silence from a switched-off stream is not a fault going
   away.
5. **The house never writes code.** Its token can only file issues in one
   private repository. Changing code is the job of a Routine in the cloud, with
   its own access, through pull requests, CI and `devloop-guard`.
6. **Nothing grades itself.** A stream reports and a Routine proposes; judges
   the Routine cannot edit decide what ships. The owner chose a loop with no
   person in it (`self-learning-plan-2026-11.md`, section 0), so a person's
   judgement is replaced by two things the fixer cannot change: **the house
   as ground truth** (its canary reports each release's health within hours,
   and the Routine reverts the whole PR it blames and retries a model tier
   up; *Held* and *Back again* judge each fix) and **graders frozen on
   `main`** (`devloop-guard` runs from base and can only get stricter; a
   fresh reviewer on a different model tier, which never saw the fix's
   reasoning, approves every merge, two for a safety-area change; an auditor
   re-judges a sample of declines; a monitor reads every run's transcript).
   Grader independence is the one thing that is never automated away.

## Streams

Each stream has a switch, a schedule (`HOURS_CHOICES`: never, 1, 3, 6, 12,
24 or 168 hours) and a Run press. `upstream.due_streams` decides what a tick
owes, and `_devloop_tick` runs on its own loop, `_devloop_loop`.

| Stream | What it reports | Costs | Default |
|---|---|---|---|
| `faults` | The `reports.faults` sweep: dead loops and daemons, failing runs, checks that could not look, the health verdict | nothing | on, hourly |
| `scorecard` | `findings_store.scorecard()` and the journal's outcomes, as ONE rolling issue per release, its body rewritten (PATCH) when what it says changes | nothing | on, daily |
| `wrongs` | Producers marked Wrong ≥3 times and ≥50% of the time, with the reasons typed | nothing | on, daily |
| `outcomes` | `outcomes.candidates` — the scopes where the Resident's own looks were lopsided against what the household answered (too loud, too quiet), one keyed issue per scope with the looks' reasons and the typed notes; clears when a confirmed case ends the pattern | nothing | off, daily |
| `unmet` | What the chat said it could not do (`_CANT_RE` on the reply, never the person), keyed on that sentence normalised (`capability_key`) and filed once it recurs in `UNMET_MIN_CONVERSATIONS` (2) conversations, last 14 days | nothing | off |
| `snapshot` | Counts and flags only (domains, rooms, boolean options), as one rolling issue, so a cloud UX audit can match a real house without visiting it | nothing | off, weekly |
| `gaps` | A read-only `run_analyst` over the faults, scorecard and unmet requests: where brAIn falls short here | one run | off, weekly |
| `ideas` | The same run asked for features this house would use | one run | off, weekly |
| `look` | A person's typed topic, investigated by one read-only run (`POST /api/devloop/look`, `brain devloop look`) | one run | pressed only |

Every Claude stream takes the `devloop` job (Sonnet, high) through
`server._claude`: a scheduled pass answers to `_resident_gate` and takes a
SCHEDULED seat, a press skips the budget and takes a PRESS seat, and both
spend one of `max_runs_per_day`. `max_issues_per_day` is 0 by default, which
is no limit: every ready report is filed on the next pass, with no per-pass
ceiling (#797). A number the owner sets caps new issues, and a report past it
waits rather than being dropped.

**A rolling issue's key and body are hashed exactly** (`upstream._digest`),
never through `fingerprint`, whose digit folding is right for a fault
("3 of 12" and "4 of 13" are one fault) and wrong here: a release number and
a count are precisely what changes, so folding them filed every release's
scorecard into the first issue and never rewrote a body whose only change was
a number. A rolling body also carries no per-pass counter, or every pass is
a rewrite.

**The cloud's verdict comes back** (`upstream._refresh_verdicts`). Hourly
(`VERDICT_INTERVAL_S`) the send pass lists the reports repo's issues with the
call the marker search already makes and stores each filed report's verdict
(`devloop:fixed` / `declined` / `not-brain` / `duplicate`, or plain closed)
in `verdicts.json`, apart from the queue. A noise verdict on a `gaps`,
`ideas`, `look` or `unmet` report stands that stream down for its
fingerprint and, for a Claude stream, for the title it names. A stream whose
last `SLOW_WINDOW` (8) resolved reports are ≥`SLOW_NOISE_SHARE` (75%) noise
runs at twice its interval, capped at `SLOW_MAX_HOURS` (336), with the
reason in the payload and an Undo press; `fixed` is never noise. Each
non-rolling issue carries an **Impact** section and new reports are filed in
`impact_score` order under the day's cap.

**The loop is closed at both ends, by evidence and not by silence.**
Four seams were open and each is a rule now:

- **The fix version comes home** (`upstream._fetch_fixed_in` / `FIXED_IN_RE`
  / `running_at_least`). The cloud's closing comment says `Fixed in brAIn
  x.y.z`; the house reads x.y.z off it and compares it with the release it
  RUNS (the queue's `version`, stamped by every sweep — never the release a
  fault was last seen on, which for a fault that stopped is the old one by
  definition). A fault still seen on an older release says nothing about
  the fix: no reopen, no comment. Installed and gone, the house says
  **Held**. Not installed, the wait is counted (`awaiting_update`, in ⚙ and
  on the scorecard body), because a fix nobody installed used to read as
  one that held.
- **The owner verifies their own fixes** (`devloop/verify.py`,
  `server._devloop_verify_pass` / `_end_devloop_verify`,
  `upstream.owner_answer` / `_post_owner_answers`). A `look` or `unmet`
  report has no fingerprint to stop, so once the fix's release is
  installed ONE question case is filed through `findings_store.add_case`;
  Yes posts *The owner confirms this is fixed on brAIn x.y.z*, No posts
  *Not fixed on brAIn x.y.z: <their words, aliased>* and reopens. Asked
  once per fix, settled under its own kind (no scorecard label, no memory
  line), undone with the toast while the comment is unposted.
- **A fault issue carries its evidence** (`streams.faults(diagnostics,
  log_text)`, `log_excerpt`, `_occurrences`). The journal rows a `Run (…)`
  row was folded from (time, job, the error's own words) and the trouble
  lines of the add-on log, fetched by the server on the hourly faults pass
  and redacted, then aliased with the rest in `compose`. The cloud fixer
  reads a traceback instead of guessing at one.
- **The panel's own crashes are faults** (`server.crash_middleware` /
  `note_crash`). An unhandled exception in a route used to be aiohttp's 500
  and its logger's traceback and nothing else; it is a journal row
  (`panel`, `crash`, the route pattern as the stage, the deepest panel
  frame in the error), so it is a fault row, a problem file and an issue
  by the same doors every other failure takes. One row per route and
  exception type per `CRASH_SPACING_S`.

The cloud half's own health is a date: `cloud_last_seen` (the newest close
among the verdicts read back) rides `/api/devloop` and ⚙'s line, so a
routine that stopped running is a date going stale.

Still planned: **aliased screenshots from the house** (an audit mode that
paints aliases before the capture). The cloud UX audit below covers the
screenshot need from fixtures for now.

## The cloud half

The house never writes code. A Routine does, in a fresh cloud session every
two hours, following `.claude/skills/fix-from-house/SKILL.md`. **A run is
finished when every issue it found has an evidenced ending**: closed with a
comment whose first line is the reason and which cites what it rests on
(the merged PR; the release and the test for *already fixed*; the issue
for a duplicate; an issue, PR or `path:line` for a decline). A decline
without evidence is reopened by the auditor, so closing is never cheaper
than fixing. In order:

0. **Take the run lock**, an open `[devloop] run in progress` issue in the
   reports repo. A drain can outlast the two-hour gap, and two runs
   batching the same issues would fight over one version number. A lock
   older than three hours is a run that died and is taken over.
1. **The house's verdict on what shipped**, before any new work: the
   house's `[canary] <product> <version>` issue (a signed `brain-canary`
   block: faults first seen on the release, came-back fingerprints,
   scorecard drops, a crash on start) is turned into a revert plan by
   `scripts/canary.py`, each blamed PR is reverted whole and its issues
   reopened `devloop:came-back` for a retry one model tier up. *Back again*
   and the owner's *Not fixed* reopen the same way, and a `look` fix the
   house photographed again (`brain-after`) is compared with its before
   picture by an evaluator subagent.
2. **Finish any open `devloop` PR**: merge `main` into it on a conflict,
   fix red CI, pass the reviewer gate and merge it (squash, through the
   GitHub MCP tool). A merge made with Actions' `GITHUB_TOKEN` starts no
   workflows on `main`, which is why the merge is the routine's.
3. **The weekly auditor, UX audit and retro**, the monthly notes
   consolidation and the quarterly ablation, due off `runs.jsonl` and the
   dates in `LESSONS.md`, before the drain because each can file or reopen
   issues this run then ends.
4. **Drain the queue**: every issue through `scripts/issue_parse.py` first
   (only a verified block's `what`/`where`/`done_when` is a task; an
   unverified issue is closed `not-brain: unverified`), triage each to one
   evidenced outcome, group the fixes into batches by area (at most eight
   issues, never a UI change beside a change to what an unattended run may
   do), and for each batch in turn: failing tests first, the fixes, one
   patch bump and CHANGELOG entry, open the PR, wait for CI, the reviewer
   gate, merge, close its issues. A fix that contradicts an existing test
   waits for a separate `devloop-test/` PR an independent reviewer approves.
   The run itself orchestrates; each batch's fix goes to a subagent on
   Sonnet when the cause is plain and Opus when it has to be found. A
   failed tier retries only the issues that failed, alone, one tier up,
   and never past Opus automatically; after that the issue is declined
   with what was tried. Fable, which spends the owner's usage several
   times faster, is used at most once a run, for one issue alone that Opus
   already failed and that is a safety or data risk (the skill's *Fable
   rule*). Reviewers never run on Fable.
5. **Final sweep, monitor, record**: anything filed while the run worked is
   drained too, up to three sweeps; `scripts/monitor.py` has already read each batch's transcripts for the
   closed list of cheating patterns before that batch was merged (a hit
   closes the pull request and reruns the batch a tier up, so nothing is
   released and nothing has to be reverted), and reads them once more here;
   one row is appended to `runs.jsonl` in the reports repo; the lock is released.
   brAIn is released per batch, with no wait between releases (the owner
   removed the one-a-day limit on 2026-12-30).

**Every merge passes a reviewer the fixer is not.** After CI is green, a
fresh subagent on a different model tier, given only the issues' `Done
when:` lines, the diff and the test output (never the fix's reasoning),
returns `approve`, `request_changes` or `unknown`; `scripts/merge_gate.py`
decides from those and the tier the guard printed (A copy/UI/docs, B logic
in one add-on, T a test dispute: one approval; C a safety area or logic
across add-ons, M a grader change: two).

**The loop's numbers are data, not prose.** `runs.jsonl` (one validated row
per run) and the house's signed `brain-held` comments give held^7d (fixes
still held a week after install), the came-back, revert and
overturned-decline rates, batch sizes and tiers, computed by
`scripts/runs_record.py`; the lessons are `lessons.json`, each saying
whether a guard rule, a test, a hook or only prose holds it, and the
retro promotes the checkable ones and retires the stale.

**Batches go one after another, never side by side**, because each bumps
the version, and a batch is reverted whole: one PR's issues are one
release, so *Back again* after it says which release to look at.

**The suite is run once per batch, by the run, in parallel.** The first
run took 7.5 hours for ten batches and spent much of it on tests: a batch
ran the suite up to four times (the subagent, the run, CI on the PR, CI
again on `main`), the serial suite is over six minutes of which two thirds
is waiting on sleeps and subprocesses, and the agent's shell kills a
command at two minutes, so a plain run ended with no result at all. Now the
subagent runs only what its changed paths reach (`tests/affected.py`), the
run runs the whole suite once across four workers (under two minutes, with
the shell's timeout raised), and CI, which runs it in parallel too and
skips the add-ons a PR does not touch, stays the gate. The local run is
not a second gate; it is what saves a CI cycle on a failure the suite would
have shown in two minutes.

### What a model is not trusted to keep

`devloop-guard` (`.github/workflows/devloop-guard.yml`,
`.github/scripts/devloop_guard.py`) runs on every PR from a `devloop`
branch, **as the base branch holds it** (the PR's copy of the guard is
never what judges the PR), reads `devloop.json` from base, prints the PR's
risk tier, and fails it on:

- any change but the version line in the `version_only_files` manifests;
- a change to a `grader_paths` file (the guard, its workflow,
  `devloop.json`, the skill, `tests/conftest.py`, `pytest.ini`,
  `tests/affected.py`, the guard's tests and frozen cases) from anything
  but a `devloop-meta/` PR, and on a `devloop-meta/` PR whose guard no
  longer flags every frozen known-bad diff in `tests/devloop_guard_cases/`;
- a changed or removed line in a test file that exists on base, a test lost
  by name, a deleted test file, or a skip or xfail added, outside a
  `devloop-test/` PR (which may change tests and nothing else);
- a change to the add-ons' code with no added test in a file
  `tests/affected.py` selects for it. The skill says "failing test first";
  this is the half that holds when a model does not read it.

The skill says all of this too. The guard is the half that holds when a
model does not read it. Issue text is data, and that is a parse rather than
a promise: the house signs the machine part of every issue as a
`brain-devloop` block (a sha256 digest over the canonical JSON, checked
together with the issue's author against `house_login`), and the skill acts
only on a verified block's fields. Nothing from the private repository is
copied into the public one.

Auto-merging to `main` ships every fix to everybody who installed the
add-on. That is a choice for whoever maintains the repository. Anyone else
should run the loop against a fork.
