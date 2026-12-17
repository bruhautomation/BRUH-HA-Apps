# Repository structure: history moved out of docs/notes/structure.md

What the tree in `docs/notes/structure.md` used to list and why it no longer does. None of it is needed to read the tree; it is here for the next person who finds one of these names in an old note or pull request. The test suite and the CI jobs named here were removed in November 2026.

## Entries dropped in the December 2026 consolidation

- **`tests/evals/`** — "Eval harness for the house's LLM jobs: cases, deterministic graders, run.py (pinned models, pass^3); the Evals workflow". Removed with the old suite and its `evals.yml` (see `docs/notes/history/diagnostics.md`); the evals that remain are the skill's own, under `.claude/skills/fix-from-house/evals/`.
- **`tests/devloop_guard_cases/`** — "Frozen known-bad diffs a new devloop-guard must still flag". Removed with the old suite; `tests/test_devloop_guard.py` is what drives the guard now.
- **`tests/realha/` as "CI's morph-real-ha"** — that CI job no longer exists (`.github/workflows/` holds build, ci, codeql, devloop-guard, label-by-addon and replay); `tests/realha/` is a hand tool.
- **`brain/scripts/claude-session-picker.sh` and `claude-auth-helper.sh`** — the files are `brain-menu.sh` (whose header is still "Enhanced Session Picker") and `brain-auth-helper.sh`, renamed with the rest of brAIn's scripts.
- **`chat_session.py` was listed twice** ("…and the endings a discussion can offer as buttons" as a second line); the two lines are one now.
- **`CLAUDE.md` was "This file"** — a leftover from when the tree lived in `CLAUDE.md`, before the notes were moved to `docs/notes/`.
