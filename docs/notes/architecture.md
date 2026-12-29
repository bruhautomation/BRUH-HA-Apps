# brAIn key architecture

The MCP server, the startup flow, and the custom integration.

Part of the project notes (see `CLAUDE.md` › *Where the notes are*). Read this file before changing what it covers; add a rule here, in two or three sentences, not in `CLAUDE.md`. A rule that ends in […] has more behind it: search for its first words in `docs/notes/detail/architecture.md` before changing what it holds. What some of these rules cost to learn, and the tests that used to hold them, is in `docs/notes/history/architecture.md`.

## The MCP server (`brain/ha-mcp-server/ha_mcp_server.py`)

### What it is and what it offers

- A stdio MCP server that Claude Code launches itself from `/config/.mcp.json` (written by `setup_mcp_server`, `brain/run.sh:1396`); it authenticates to Home Assistant with `SUPERVISOR_TOKEN` (`brain/ha-mcp-server/ha_mcp_server.py:38`), so it needs no token of its own.
- Tools for entity states, device control, areas (`get_areas`), registries (`get_registry`: areas/floors/labels/devices/entities/integrations/users over the WebSocket API), dashboard reads (`list_dashboards`, `get_dashboard`), camera snapshots (`get_camera_snapshot`, returned as MCP image blocks), history and long-term statistics (`get_history`, `get_statistics`, over the WebSocket API), service calls (`call_service`, with an optional `return_response` over WebSocket for services that answer with data), logs, template rendering and config reload.
- `get_registry`'s entity rows carry `device_class` and `original_device_class` once `name_filter` narrows them to 100 or fewer (`MAX_TYPED_ENTITIES`, `brain/ha-mcp-server/ha_mcp_server.py:7546`), because Core's entity listing carries no device class and the narrowed rows are read again through `get_entries`, which "what is this shown as" needs and a whole-house listing does not.

### Adding a tool

- **A tool is a function, its schema in `TOOLS` and one line in `TOOL_IMPLEMENTATIONS`** (`brain/ha-mcp-server/ha_mcp_server.py:8874`, `:11796`). The mapping is name → function *name*, late-bound so a patched implementation is the one called, and each tool's argument contract (`_TOOL_SPECS`, `:11938`) is derived from its `inputSchema`, so the schema is the one place that says what a tool accepts.

### Tools that are neither reads nor house actions

- **What a device shows as** (`set_device_class`, `show_switch_as`, `stop_showing_switch_as`, `set_sensor_display`): each is one brAIn Power Tool reached through `call_service` (`CONTRACT_ROUTED`, `:488`), gated like any other action, denied to the analyst (`ANALYST_DENIED`, `brain/panel/engine.py:1008`) and hidden from voice (`VOICE_HIDDEN_TOOLS`, `:12048`), because each rewrites the registry or a helper that dashboards, automations and voice stand on. […]
- `offer_resolutions` changes nothing and is not a read either: it puts the ways the finding under discussion could end on the person's screen, and the panel reads the call off the conversation it is already streaming. It is denied to the analyst (`brain/panel/engine.py:960`), because an unattended run has nobody to offer them to, and listed only on the chat's channel (`CHAT_ONLY_TOOLS`, `:12132`), because anywhere else its schema is cost with no use.

## The startup flow (`brain/run.sh`)

The order is `main()` at the bottom of `run.sh` (`brain/run.sh:2748`); the panel is last because it is the foreground process.

1. Environment initialization (`/data` for persistence, and the permission switch's one word in `/data/brain-permissions`, before ttyd can read it), then the Claude Code update (`update_claude_code`). Its npm install downloads to a cache under `/tmp` that is removed after it: npm never removes a release from a cache, and under `/data` it grew by one with every update. `trim_npm_cache` removes the old one in the home folder once it passes 300 MB, and never `_npx` beside it, where servers started with npx live.
2. Non-root user setup (`claude` UID 1000, the `claude-run` wrapper, the shell profile, and the user-editable `/config` YAML handed over by `own_ha_config`).
3. Health check (`run_health_check`), after the wrapper it looks for exists.
4. Tool installation, then the `brain` / `ha` CLI dispatchers (`install_cli_tools`), then persistent packages.
5. Context generation (`/config/CLAUDE.md`, by `ha-context-gen.sh`, unless `auto_generate_context` is off). **Everything but the User Notes stays under 30 KB** (`CONTEXT_BUDGET`; past it the log names the three largest sections, and the consolidator passes that line on), because every session in `/config` reads all of it. So a list a tool answers is a count and the tool's name, and a tool is described in its own description, never here: this file says which tool answers what, and only the rules no single tool can carry.
6. Stale MCP and plugin cleanup (`cleanup_all_mcp_references`, `brain/run.sh:1199`): removes old `/api/mcp`, `homeassistant-config` and `claude-homeassistant-plugins` entries from Claude Code's configs, and clears the voice session mappings in `/config/.brain/sessions/` so a resumed session cannot carry a stale MCP connection.
7. MCP server configuration (writes `/config/.mcp.json` with proper ownership), then its watchdog.
8. Assist scoping, then the custom integration deployed to `/config/custom_components/brain/` (*Deployment and restarts* below; a first install is announced only once Home Assistant can find it, by `announce_when_findable`, the block every BRUH `run.sh` carries word for word: the reason is in `docs/notes/boxes.md`), then the retired Morph add-on stopped and its integration deleted (`retire_morph_addon`, never an uninstall, because that deletes its data) and Morph's service started, supervised by a health probe (`start_morph`).
9. Background daemons: usage-limits tracker, memory consolidator, study watcher.
10. Optional: the Assist and Automation integrations. The automation listener is **supervised** like ttyd below and leaves a liveness mark in `/config/.brain/cache/automation_listener.json` (`docs/notes/mcp-voice-integration.md`).
11. […]
12. The panel: the foreground process and the ingress target.

### The panel binds first

- **It binds its port before the slow half of its start** (`server.make_app` › `on_startup` / `_startup_work`, `brain/panel/server.py:36326`, `:36406`), because aiohttp binds only after every `on_startup` hook returns, and anything slow there is a 502 on ingress for the whole start.
  - Before the bind, only what a route cannot do without: the queue rebinds, the static files, the add-on options sync (every effective setting a route answers with), the findings reconcile and migrations (a route must never act on a fix row a restart orphaned), and starting the sign-in check (the status route reports it).
  - Everything else is a task finished after the bind. `starting_middleware` (`brain/panel/server.py:35699`) holds a request that needs it and then answers rather than holds: the root waits up to `STARTING_PAGE_WAIT_S` (1.5 s, `:35648`) and then gets a small page that reloads itself off `/api/ready`; an API route waits up to `STARTING_WAIT_S` (8 s, `:35647`) and then gets a 503 `{"starting": true}` that the panel's `api()` retries. `/api/ready`, the terminal and the panel's own files are never held (`_STARTING_OPEN`).
  - A start that fails half way still opens the gate (`_startup_work`'s `finally`), because otherwise every route answers 503 forever; the fault is carried by `/api/ready`.

## The custom integration (`brain/custom_components/brain/`)

### The sidebar entry

- **The sidebar entry is the integration's, since 4.0** (`morph/__init__.py`, `morph/frontend/shell.js`, `docs/design/brain-morph-merge.md`). One custom panel at `/brain`, registered whatever ⚙ › Features says and re-registered (`update=True`) when the assistant's name or the Morph switch changes; administrators only while the dashboard is off (`panel_spec`).
  - It frames brAIn's ingress page (`?shell=1`, the session made and validated by the shell the way Home Assistant's own ingress view does) and draws Morph natively between that page's bars as the Home tab, because Morph hosts Lovelace cards and no framed page can. The two talk by `postMessage` with each other only.
  - The panel is set up once per process by the first non-insight entry (`__init__.py`, `_morph_entry`); a failure is logged and never fails brAIn's entry, because the sensors, voice and the services do not need it.
  - While it is registered the integration rewrites `/config/.brain/shell.json` every 240 s (`SHELL_BEAT_S`, `morph/const.py:55`), and the add-on hides its own ingress entry only while that mark is fresh (900 s, `SHELL_STALE_S`, `brain/panel/shell_link.py:37`), undoing only a hide it made, so a missing shell always leaves a way in.

### Deployment and restarts

- The add-on deploys the integration to `/config/custom_components/brain/` at every start (`deploy_custom_integration`).
- **A restart of Home Assistant is asked for only when the integration's CODE changed, in every BRUH add-on**, because every release bumps the manifest version and a version comparison would ask for a restart on every update.
  - `fingerprint.py` is one file copied unchanged into every BRUH integration and into Bambu's panel as `integration_fingerprint.py`; its shell twin, `integration_fingerprint` / `integration_restart_verdict` (`brain/run.sh:1935`, `:1957`), is one block copied into every run.sh.
  - The fingerprint hashes what Core reads at load (`*.py`, `*.json`, `*.yaml`), leaving out the manifest's `"version":` line and a module's `VERSION = "x.y.z"` line (BRUH Garden's const.py carries the release), and never reads `frontend/`, `www/`, `static/`, `brand/`, caches or hidden files (`SKIP_DIRS`, `fingerprint.py:39`), because a page reload picks those up.
  - The integration takes it at IMPORT (`LOADED_FINGERPRINT`, `fingerprint.py:89`), because the add-on may overwrite the files afterwards, and writes it beside the version in its record at setup (brAIn `/config/.brain/integration_loaded.json`; the siblings `/config/.<domain or slug>/integration.json`). run.sh compares the deployed copy's fingerprint with the record's.
  - Same code → no restart: brAIn's run.sh removes a stale marker, moves the record's version on (the integration writes the record only when it does not name the code loaded, one config entry at a time under `_LOADED_RECORD_LOCK`: every entry records it as it is set up, and one that had read the record just before put the old version back) and fires `brain_restart_required` so a Repairs issue an earlier update raised comes down (`no_restart_needed`).
  - A record with no fingerprint was written by an older integration that cannot say what it loaded: a restart, once.
  - brAIn's marker carries the fingerprint, and the integration (`_restart_done`, `__init__.py`), the panel (`server._integration_versions`, so the health verdict, `sensor.brain_status`, the fault list and the version chip) and Morph's banner (`morph/websocket.py` `restart_owed`, `d.restart`, never "add-on version ≠ integration version") read the same two files by the same rule.
  - The siblings' only voice is the deploy log line, except Bambu, whose panel speaks (`ha_setup.restart_owed`, `docs/notes/bambu.md`), and BRUH Cooking, whose integration raises a Repairs issue (`docs/notes/cooking.md`).
- **A frontend-only update is a page reload**: brAIn's panel modules are no-cache or stamped (`morph/static.py`); BRUH Print's and Bambu's cards and BRUH Garden's cards carry the file's hash on their URL and the integration re-registers it when the hash moves (`_follow_card` in Print and Bambu, `_follow` in BRUH Garden, every 60 s); BRUH Cooking's panel is registered again under the new bundle hash (`frontend.async_follow_bundle`).

### Services and entities

- Registers a `ConversationEntity` (`conversation.py`) so "brAIn" appears in Settings › Voice Assistants.
- **The integration's own services are the registrations in `__init__.py`, and the Power Tools register themselves out of their catalog** (`async_register_power_tools`, `power_tools.py`). The own services are `brain.send_prompt`, `run_task`, `clear_conversation`, `run_insight`, `add_memory`, `answer_question`, `study`, `ask`, `intent`, `add_todo`, `notify` (`notify_kinds.py`) and `check` (`__init__.py`), plus `brain.minecraft_job` (`minecraft.py`); a list of them written anywhere else is a copy.
- Insight jobs (config entries of type `insight`): scheduled Claude reports rendered to the job's insight sensor (a `markdown` attribute and a ready-to-paste `card_yaml`, both kept out of the recorder); their prompts support HA templating.
- `sensor.brain_health` (`ok`/`degraded`/`failed`) reads the verdict out of the diagnostics mirror rather than recomputing it, so the panel, the sensor and `brain report` give one answer (`docs/notes/diagnostics.md`).
- Usage-limit sensors read `/config/.brain/usage_limits.json` (real Anthropic account utilization; it needs an OAuth/subscription login, `docs/notes/auth-usage.md`).

### Talking to the add-on

- **Transport**: the worker pool serves an internal HTTP API (port 8098 by default, `brain/integrations/assist-worker-pool.py:146`; `/config/.brain/api_endpoint.json` says it is up, `api_token` is its key, and the host is the Supervisor's answer, `addon_address.py`, never the file's). The integration streams deltas into the chat log over SSE and falls back to file IPC; a `binary_sensor` reports the pool's health.
- **An integration never calls the Supervisor with `SUPERVISOR_TOKEN`**: Home Assistant ends that in 2027.6. Use `homeassistant.components.hassio.get_supervisor_client`, as `addon_address.py` does.
- **File IPC** goes through `/config/.brain/`: the integration writes a request JSON under a unique per-request id into `requests/`, the add-on processes it and writes the response under the same id into `responses/` (`bridge.py`).
- **Conversation continuity**: the assist listener maps `conversation_id` → Claude session uuid in `/config/.brain/sessions/` and resumes the session on follow-up turns (`--session-id` / `--resume`), falling back to replaying recent history when resume is not possible. The mappings are cleared at every add-on start (step 6), so continuity holds within a run of the add-on, not across its restarts.

### Power Tools (`power_tools.py`)

- BRUH Power Tools: 102 admin-gated registry-management services under `brain.*` (`POWER_TOOLS`, `power_tools.py:4264`): areas, floors, labels, categories, entities, devices, integrations and their options, group members, helpers, zones, persons, blueprints, statistics and their repair, users and their groups, backups, Z-Wave nodes, the energy dashboard, Thread networks, Home Assistant's own addresses, dashboards and their resources, repair issues, orphaned references, what an entity shows as, timed holds (`turn_on_for`, `turn_off_for`, `list_holds`, `cancel_hold`), `step`/`cycle`, `install_updates` and `set_polling`. […]
- **Nothing is create-only**: every attribute a `create_*` accepts has a service that changes it later, and every registry object that can be created can be renamed (or updated) and deleted, because a house cannot otherwise undo what brAIn made. One exception today: a user made with `create_user` cannot be renamed (only enabled, disabled, regrouped or deleted). `stop_showing_switch_as` is the same rule for "Show as" (below).
- An `update_*` writes only the fields the caller named (`_partial_update`, `power_tools.py:342`), because filling the rest from `call.data.get()` blanks them.
- **The via_device chain is somebody else's data, so nothing walks it by recursion.** `disable_device` climbs `via_device_id` to disable a hub once its last live child goes, and `enable_device` climbs it back down, on a chain nothing in Home Assistant makes acyclic, because `via_device_id` is whatever id an integration reported. […]

### "Show as"

- **"Show as" is one setting reached three ways, and each Power Tool takes the way the entity dialog takes** (`power_tools._set_device_class` / `_show_switch_as` / `_stop_showing_switch_as` / `_set_sensor_display`).
  - **A device class override** (a binary sensor as a door, a cover as a garage, a switch as an outlet, and the other domains in `DEVICE_CLASS_ENUMS`, `power_tools.py:689`) is `async_update_entity(device_class=)`. Core checks nothing (`config/entity_registry/update` takes any string), so the value is checked against the domain's `<Domain>DeviceClass` enum read off the running core, and a core that will not say is refused rather than written unchecked. Every entity is checked before any is written, and choosing the integration's own class stores `None`, so a later change upstream still lands.
  - **A sensor's or a number's class is refused** (`DEVICE_CLASS_REFUSED`, `power_tools.py:700`): it decides the unit, long-term statistics group units by the class on the state (`sensor/recorder.py`), and the frontend does not offer it either.
  - **A binary sensor made in the UI's template helper takes no new class** (`_ui_template_binary_sensor`, `power_tools.py:1105`: platform `template` with a config entry). Its type lives in the helper's own options, and a registry override would beat it and mask every later change made there, which is why the frontend's entity dialog hides the override for exactly that case (`_hideDeviceClassOverride`). The refusal names where to change it; an empty `device_class` still clears an override already on one, and a YAML template sensor (no config entry) takes an override as before.
  - **A safety class is not changed by a request alone** (`SAFETY_DEVICE_CLASSES`, `power_tools.py:721`: smoke, gas, carbon monoxide and moisture (leak), the same set as `HOT_SAFETY_CLASSES`, `brain/panel/signals.py:207`, spelled twice because the integration cannot import the panel). […]
  - `show_switch_as`'s entity selector offers the wrapper domains (cover, fan, light, lock, siren, valve) as well as `switch`, because its handler accepts either half of the pair.
  - **A switch shown as another kind of device is the `switch_as_x` helper, driven through its own config flow.** What the flow offers (the target domains, and whether `invert` exists, from 2024.2) is read off the form it returns, never from a version number, and a 2023 form listing `{value, label}` dicts is read too. […]
  - **Nothing is create-only.** `stop_showing_switch_as` takes the helper or the switch, lists the automations, scripts and scenes that used the entity going away (`_references_to`, `power_tools.py:848`), and has a dry run. A fan from an integration cannot be shown as a light, and the refusal names what can be done: the plug's switch through `show_switch_as`, or a binary sensor's or cover's class through `set_device_class`.
  - **Sensor display** writes only the named keys of the `sensor` entity options and keeps every other key there, because those options are not brAIn's alone. A unit is checked against `UNIT_CONVERTERS[original_device_class].VALID_UNITS`, because Core converts by the sensor's own class, not an override.
