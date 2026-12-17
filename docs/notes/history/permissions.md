# brAIn permissions: history moved out of docs/notes/permissions.md

What each rule in `docs/notes/permissions.md` cost to learn: the release that got it wrong, the bug that showed it, and the tests that once held it. None of it is needed to follow the rules; it is here for the next person who wonders why the switch, the approval card or the settings files work the way they do. Pointers to tests under `tests/` name files that were removed in November 2026 with the old suite; the rules they enforced still hold.

## The act-without-asking switch

- **A security default may only fail closed, and `${VAR:-default}` cannot express one.** `run.sh` writes `BRAIN_CLAUDE_PERMS_FLAG=""` for the OFF case, so `brain-menu.sh`'s old `${BRAIN_CLAUDE_PERMS_FLAG:-$PERMS_FLAG}` — with `PERMS_FLAG` initialised to `--dangerously-skip-permissions` — substituted the dangerous default on the *normal* path, not just when the env file was missing. Every picker session ran with prompts disabled whatever the option said. The comment at the top of `brain-menu.sh` still tells it.
- **How the terminal gets it.** The switch used to be a flag baked into ttyd's launch command, which is what made a change wait for a restart.
- **A failed write must never leave the path empty of a file.** The old recipe deleted the file on a failed write; `test_the_old_recipe_did_fail_open` showed that delete making the reader fall back to the boot flag, which is exactly what a failed OFF was trying to take away.
- `tests/test_permission_mode.py` drove the shell reader over every file shape, lifted `publish_permission_switch` out of the real run.sh, ran the real `brain-terminal-start.sh` and `brain-menu.sh` against a recording `claude-run`, and drove both doors through the real routes, the real `_options_poller` and `_options_sync`, the chat through `fake_claude_chat.py`, the failed-write recipes in Python and shell against the old one, and `terminal_sessions` over fake process tables and a real one.

## The chat's approval cards

- **A refusal is not a failure, and the chat has to say which.** A call outside the allow-list used to arrive as a plain red Error, indistinguishable from a crash.
- **"Always allow" hands back the CLI's own suggestion.** `fake_claude_chat.py` validated `updatedPermissions` against the SDK's shape and failed the turn on anything else, so a test could not pass on an update the real CLI would throw away. `tests/manual/measure-permcard.mjs` drove the real card at 390 and 1200 in CI's old `layout` job; the script is still in `tests/manual/` as a hand tool.
- **`AskUserQuestion`.** A generic Allow handed the tool an empty answer sheet and the turn fell over — which is exactly what happened before `question_spec`.
- **An unknown control request is answered, never dropped.** `FAKE_CHAT_MODE=oddcontrol` in the old fake CLI refused to move the turn until something came back.
- **The chat and the terminal do what they are asked.** A chat that sent people to another screen (`brain.intent`'s replay) for what they had asked it to do was the complaint, and doing it directly was the household's decision.

## Settings files and background processes

- **Project settings.** Since 2.11 `settings.local.json` pre-approves only reading; anything broader there had made `dangerously_skip_permissions: false` a no-op.
- **`/data/.brain_env` has to be sourced before it is read.** `automation-listener.sh` set `MAX_TURNS="${BRAIN_AUTOMATION_MAX_TURNS:-10}"` sixteen lines above the source, so the alias kept the fallback for the life of the process — the real value landed afterwards under its own name and nothing read it again. `automation_max_turns` was pinned to 10 and `assist_max_turns` to 5 for every install, whatever the options said, and the only trace was the `MaxTurns:` line in the task log (`--max-turns 10` surfaces as `num_turns: 11` in the SDK result). `assist_tool_access` worked meanwhile, because it was read under its own `BRAIN_*` name. `brain-learn.sh` had it too, invisible because its fallbacks happened to equal the shipped defaults and the study watcher exports the vars anyway; a direct `/learn` from the terminal got the fallback. `TestBrainEnvIsSourcedBeforeItIsRead` checked the ordering in every script that sources the file, and reproduced the two orderings in a shell.
- **Listener speed.** The listeners' turn caps were add-on options (`assist_max_turns`, default 8; `automation_max_turns`, default 30; `study_max_turns`) until they were removed as truncating runs that needed one more step; the in-script fallbacks were made to match `config.yaml`'s defaults after the bullet above. `assist_tool_access` and `assist_exposure` went in 2.10.
