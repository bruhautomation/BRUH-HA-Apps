# BRUH Cooking

BRUH Cooking specifics: where it came from, the brAIn requirement, the services brAIn calls, the rename, its two test suites, and the rules kept from upstream.

Part of the project notes (see `CLAUDE.md` › *Where the notes are*). Read this file before changing what it covers; add a rule here, in two or three sentences, not in `CLAUDE.md`. A rule that ends in […] has more behind it: search for its first words in `docs/notes/detail/cooking.md` before changing what it holds. What each rule cost to learn (the release, the report, the old tests) is in `docs/notes/history/cooking.md`.

## Where it came from

- **It is kedube/ha-breville-cooking, renamed and wrapped** (imported from upstream 0.11, commit `ed21dd7`, 2026-10-27). The integration (`custom_components/bruh_cooking/`), the panel's source (`frontend/`), its tests (`tests/`), the protocol notes (`docs/api.md`) and the probe script came across whole. […]
- **The domain is `bruh_cooking`, never `breville_cooking`**, so the add-on can sit beside a HACS install of the original without two integrations claiming one folder. The rename reaches the websocket commands (`bruh_cooking/panel/*`), the panel's URL (`/bruh-cooking`), its element (`bruh-cooking-panel`), its storage key and every translation. The sidebar title is "Cooking" for Breville and Sage accounts alike (upstream switched to "Sage" when every account was Sage).

## The add-on

- **The add-on is a script and has no panel** (`run.sh`). It finds brAIn in `/supervisor/info` by slug tail AND name (the jq `BRAIN_FILTER`, the rule `devloop/siblings.spec_for` uses), exits with a fatal line when the answer was read and brAIn is not in it, and carries on with a warning when the Supervisor could not be asked — "I could not ask" is not "it is not there". […]

## What brAIn calls

- **brAIn calls services that name the appliance** (`services.py`). […]
- **brAIn's two tools** (`ha_mcp_server.cooking_status` / `cooking_control`). Listed only where the `bruh_cooking` domain is (`ADDON_TOOL_DOMAINS`). `cooking_status` is on `ANALYST_TOOLS`; `cooking_control` is on `ANALYST_DENIED`, both `GATED_MCP` copies and `CONTRACT_REFUSED_TOOLS`, because a start heats an oven or a bath. […]

## The restart after an update

- **A restart nobody made is said where people and brAIn look, not only in the add-on's log**, because Home Assistant keeps running the integration it loaded before the update and answers from the old code for days. […]
- **run.sh says a restart of Home Assistant only when the integration's code changed** (`integration_fingerprint` / `integration_restart_verdict` against `/config/.bruh_cooking/integration.json`, which the integration writes in `async_setup` from `fingerprint.py`). […]
- **The restart notice is fixable and raised per update.** `restart_required` is fixable like brAIn's own restart notice: submitting it restarts Home Assistant (`repairs.RestartFlow`). It carries the on-disk fingerprint it was raised for (`data.for`), and a newer copy deletes and raises it again, because Home Assistant keeps a dismissal when an issue is raised again under the same id, so "Ignore" on one update would hide every later one; brAIn's `cooking_restart_required` stands aside while Cooking's own exists, dismissed included.

## Offline: what is said and what is kept

- **An offline appliance reports no readings, and the registry is never asked by identifiers.** `describe` (`services.py`) answers `current_temperature` and `time_remaining_minutes` as `None` unless the appliance is online and the cloud connected: the status object keeps the last reading, and brAIn repeated it as if it were now. Devices are found with `coordinator.device_for` (this integration's own devices, matched on the serial) rather than `DeviceRegistry.async_get_device(identifiers=…)`, which Home Assistant deprecates and logs at every start. Held by `bruh-cooking/tests/test_services.py`.
- **Offline says why, from what is observed** (`coordinator.offline_report`): Breville refusing the sign-in (an auth error from the refresh, the websocket or a command), the cloud connection down, or the connection fine while the appliance reports offline — each with one thing to try. The thing to try is its own field (`to_try`), never folded into the reason, so an entity shows it on its own line. Sign-in, cloud, online/offline and cook start/stop are logged once per change at info, never with a token or an email.
- **How long is said from `last_contact`, the time shown beside it**, never from a clock that starts with Home Assistant, which says "under a minute" beside a cook days old. […]
- **`offline_since` is only ever a real last contact, and the time the text names is the field beside it** (`offline_report` returns `since` and `not_seen_since`), so the field and the text can never disagree. […]
- **Readings keep their last value, marked as old; controls go unavailable.** The problem and cooking binary sensors stay available while the appliance is on the account: problem keeps its last error (`Appliance.last_error`, the error last reported in contact, kept in `.storage`, because an offline report carries no error, so `status.error` reads `none` once contact goes, and a restart starts from a blank status). […]
- `last_cook` is `coordinator.cook_summary`: "no cook yet" before one, otherwise only the fields known (a blank target or time is left out, and filled in from later reports of the same cook), the target in the house's unit, and `settings_from`, its times in the house's zone (the record in `.storage` keeps UTC). […]
- **That record is written only when something is seen**, so an appliance already offline when it began to be kept (or a record lost with its config entry) has none, and its outage would be dated from the restart that began watching for it. […]

## Cooks and presets

- **A sous vide preset cooks the whole degree it shows, on every path that says it.** In a °F house the panel shows a built-in preset's °C converted and rounded to a whole °F, and `presets.applied_settings(fahrenheit=True)` rounds the °F value (`builtin_fahrenheit`) and converts back for the device (56 °C is 132.8 °F, shown and cooked as 133 °F, sent as 56.1 °C); Celsius houses are untouched. […]
- **A built-in preset that does not pasteurize says so, in the panel and in `get_presets`** (`Preset.note`, worded in `presets.NOTE_TEXTS` and in the panel's `presets.note.*`). Judge it by time at the centre of a 25 mm piece from the fridge, not by temperature alone: medium-rare steak is above 54.5 °C and still comes up short in 90 minutes, while 60 °C for 90 minutes is enough. Held by `bruh-cooking/tests/test_services.py`.
- **Every cook says where its settings came from** (`settings_from`, on `last_cook` and on `get_status`'s `next_cook`). […]
- **`next_cook` says in words what Cook would do** (`services.next_cook_summary`): the temperature, whether there is a timer and when it starts (once up to temperature, or on Continue), and for the oven the mode, the wait for Start on its panel, the preheat and what happens when the time is up, all from the settings `build_manual_steps` sends (the oven's from `bov950_phase`, so a temperature, level or time it fills in or keeps to the mode's limits is said as it will be sent, and a mode it cannot start says so). […]

## The account and entity ids

- **The account says how it stands, in Home Assistant and in the add-on's log.** […]
- **Entity ids are never renamed on their own.** Home Assistant fixes an id when the entity is created, so an appliance renamed later keeps ids from the old name while the friendly names follow the new one. […]

## Out of contact: Problem, Error and the controls

- **Out of contact is said with a time, and leaves no cook-only entity unavailable.** […]
- **Offline alone is not a problem** (`coordinator.offline_problem`). A sous vide stick lives in a drawer, so an appliance that went quiet idle leaves Problem off (`stale`, `as_of`), one never heard from reads unknown like Error and Cooking (report 3070), and Status says offline, why and what to try. After ten minutes out of contact Problem turns on for a cook that was open (`cause: lost_during_cook`) or a refused sign-in (`sign_in_refused`); an appliance's own error is `error`. This went back and forth (reports 1296, 1461, 1734, 2996): do not turn it on for offline again. A cloud that cannot be reached is the account sensor's to say.
- **The two settings numbers stay editable while the appliance is offline, and the seafood note fits shellfish.** […]
- **Offline is said on Status, never on Error, and nothing offers a start that cannot happen.** Problem carries the offline attributes too, on or off (above). The Error sensor says only what the appliance reported (`ERROR_OPTIONS` and `none`), because an `offline` Error beside Status reads as Status said twice. `next_cook.summary` out of contact starts with "It cannot start until it is back online." and has no `tip` (the tip offered presets to start).
- **A cook an error stopped is still on the appliance** (`ApplianceStatus.cook_loaded`: the report says active, under the error). It may carry on, so the Cook switch stays on, `stop` is sent, and every start is refused (`coordinator.ensure_can_start`, which also refuses out of contact). Read from the appliance's own report, not from the kept last cook: an oven can keep an error in its list after the cook is over.
- **A stop out of contact is never answered "isn't cooking"**, which nobody knows then. The appliance offline: refused with `cannot_stop_offline` when a cook was open as contact went (somebody has to go and stop it), and an answer that nothing was stopped otherwise. […]
- **The next cook's settings are kept in the coordinator's record (`settings` in `.storage`), not read back from the entities.** While a cook runs, Target temperature, Cook time and the oven's selects show that cook, so restoring from their last states made a restart mid-cook turn "50 °C, 7 min left" into the next cook, which was sent as it stood. The entities' last states are used only for a record that has no settings yet and no open cook (`may_restore_settings`).
- **A refused websocket is tried again** (`_run_websocket`, every `WS_RECONNECT_MAX`), while the sign-in notice is raised: one passing 403 from Breville used to end the live connection until somebody signed in again.
- **A connection the cloud closes is not yet lost contact** (`coordinator._connection_closed`). The cloud ends a healthy connection from time to time and takes the next one at once, so one that had stood `WS_RENEW_GRACE` gets that long to be replaced before anything reads disconnected; one that closes soon after it opens, a refused sign-in, an unload and Home Assistant stopping are said at once, and contact is always dated from the moment the connection closed.
- **While a closed connection is being replaced, only a stop is sent.** Then `connected` is still true, so no entity goes unavailable, but nothing is seen (`coordinator.renewing`): the last report may be `WS_RENEW_GRACE` old, on an appliance that heats. Every other command to the appliance calls `coordinator.ensure_seen` before anything is sent, and before an answer read from the last report; a stop is sent whatever that report said, and its answer says it cannot be seen.
- **Whether a cook is open is one rule, `coordinator.cook_open`, and an error does not close it.** In contact it is `status.active`; out of contact it is the kept last cook with no `ended_at`, because the status object reads inactive whenever the appliance is offline, and a reader of `status.active` would treat a cook left open as contact went as over. […]
- **An unavailable control is explained where it can be read, and the next cook's controls are named.** An unavailable entity carries no attributes, so out of contact the status sensor and `get_status` carry `unavailable_controls` (entity ids) and `unavailable_controls_reason` (the names in a sentence, and that they come back once it is online). […]

## Tests and the devloop

- **Two suites the repository's stubbed Home Assistant cannot run**: `bruh-cooking/tests` stands up a real Home Assistant (`pytest-homeassistant-custom-component`, pinned in `requirements_test.txt`, Python 3.13) and the panel's is vitest (`bruh-cooking/frontend`, `npm run check`: typecheck, tests, build). […]
- **The devloop knows it as a sibling** (`devloop/siblings.CATALOG`, key `bruh-cooking`, label `devloop:bruh-cooking`). `devloop_guard` counts `bruh-cooking/tests/` and `bruh-cooking/frontend/test/` as tests, so a fix there with a test beside it is not "a code change with no test change".
