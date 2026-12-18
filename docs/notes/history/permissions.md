# brAIn permissions architecture: history moved out of docs/notes/permissions.md

What some rules in `docs/notes/permissions.md` cost to learn: the bug that asked for them, the release that got them wrong, and the tests that held them until the suite was removed in November 2026. None of it is needed to follow the rules; it is here for the next person who wonders why the code reads the way it does.

## Defaults and the env file

- **A security default may only fail closed, and `${VAR:-default}` cannot express one.** `run.sh` writes `BRAIN_CLAUDE_PERMS_FLAG=""` for the OFF case, so `brain-menu.sh`'s old `${BRAIN_CLAUDE_PERMS_FLAG:-$PERMS_FLAG}`, with `PERMS_FLAG` initialised to `--dangerously-skip-permissions`, substituted the dangerous default on the *normal* path, not just when the env file was missing. Every picker session ran with prompts disabled whatever the option said.
- **`/data/.brain_env` has to be sourced before it is read, and "after" looks exactly like "never".** `automation-listener.sh` set `MAX_TURNS="${BRAIN_AUTOMATION_MAX_TURNS:-10}"` sixteen lines above the source, so the alias kept the fallback for the life of the process: the real value landed afterwards under its own name and nothing read it again. `automation_max_turns` was pinned to 10 and `assist_max_turns` to 5 for every install, whatever the options said, and the only trace was the `MaxTurns:` line in the task log (`--max-turns 10` surfaces as `num_turns: 11` in the SDK result). `assist_tool_access` worked meanwhile because it was read under its own name. `brain-learn.sh` had it too, invisible because its fallbacks happened to equal the shipped defaults and the study watcher exports the vars anyway; a direct `/learn` from the terminal got the fallback. The fix then made both fallbacks equal `config.yaml`'s defaults; since then the three turn-cap options (`assist_max_turns`, `automation_max_turns`, `study_max_turns`) were removed altogether (`brain/run.sh:406`) and each script's number is its own runaway guard (40, 200, 60; `docs/notes/runs.md`). `TestBrainEnvIsSourcedBeforeItIsRead` checked the ordering in every script that sources the file and reproduced the two orderings in a shell.

## "Let brAIn act without asking"

- **How the terminal gets it.** The flag used to be baked into ttyd's launch command, which is what made a change wait for a restart.
- **A failed write must never leave the path empty of a file.** The old recipe deleted the file on a failed write, which fell back to the boot value and failed open; `test_the_old_recipe_did_fail_open` showed it.
- The switch was a single checkbox in ⚙ › Permissions until it became the middle step of the ask / act / no-limits scale (`#setPermLevel`), which also carries YOLO mode.
- `tests/test_permission_mode.py` drove the shell reader over every file shape, lifted `publish_permission_switch` out of the real run.sh, ran the real `brain-terminal-start.sh` and `brain-menu.sh` against a recording `claude-run`, and drove both doors through the real routes, the real `_options_poller` and `_options_sync`, the chat through `fake_claude_chat.py`, the failed-write recipes in Python and shell against the old one, and `terminal_sessions` over fake process tables and a real one.

## The chat's approval card

- **A refusal is not a failure, and the chat has to say which.** A call refused by the allow-list used to arrive as a plain red Error, indistinguishable from a crash.
- **"Always allow" hands back the CLI's own suggestion.** `fake_claude_chat.py` validated `updatedPermissions` against the SDK's shape and failed the turn on anything else, so a test could not pass on an update the real CLI would throw away. `tests/manual/measure-permcard.mjs` drove the real card at 390 and 1200 in CI's `layout` job, which no longer exists.
- **`AskUserQuestion` is a question wearing a permission request's clothes.** A generic Allow handing the tool an empty answer sheet, and the turn falling over, is exactly what happened before `question_spec`.
- **An unknown control request is answered, never dropped.** `FAKE_CHAT_MODE=oddcontrol` in the fake CLI refused to move the turn until something came back.
- **The chat and the terminal do what they are asked.** A chat that sent people to another screen (the replay, a Plan button) for what they had asked it to do was the complaint that made this the household's rule.

## Settings files

- **Project settings.** `settings.local.json` used to pre-approve `Bash(*)`, Write, Edit and every Home Assistant tool for every process started in `/config`, so the terminal never asked, `dangerously_skip_permissions` changed almost nothing, and the chat's approval card could never appear. Since 2.11 it pre-approves only the reading tools.
