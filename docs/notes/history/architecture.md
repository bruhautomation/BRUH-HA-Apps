# brAIn key architecture: history moved out of docs/notes/architecture.md

What some rules in `docs/notes/architecture.md` cost to learn, and the tests that held them until the suite was removed in November 2026. None of it is needed to follow the rules; it is here for the next person who wonders why the start, the restart check or the Power Tools work the way they do. The tests named here no longer exist (see `CLAUDE.md` › *Checks and tests*); nothing asks for them back.

## The startup flow

- **The ttyd web terminal is supervised.** ttyd was started once and never again, so one crash left the terminal tab on Home Assistant's 502 page until the add-on was restarted.
- **It binds its port before the slow half of its start.** The panel's `on_startup` hook used to hold fifteen migrations, syncs and the event bus, and aiohttp binds only after every `on_startup` hook returns, so ingress showed 502 for the whole of every start. The pieces left before the bind were pinned by tests: the options sync by `test_insights_option_sync`, the findings reconcile by `test_findings`, and the gate itself by `tests/test_panel_starting.py`.

## The custom integration

- **A restart of Home Assistant is asked for only when the integration's CODE changed, in every BRUH add-on.** Before the fingerprint, "the deployed version differs from the loaded one" asked for a restart on every update, including the ones that changed no Python, because every release bumps the manifest version. `tests/test_integration_fingerprint.py` drove all of it: the copies identical, shell and Python agreeing on every real integration, brAIn's and every sibling's deploy, the integration, the panel and Morph agreeing, Bambu's panel, and the cards following their files. (`fingerprint.py`'s own docstring still names that test.)
- **The integration's own service names are one list written down in two test modules** (`test_power_tools.PRE_EXISTING_SERVICES`, `test_documented_counts.CORE_SERVICES`), and neither is the authority — `__init__.py`'s registrations are, read by AST in `registered_own_services()`, which both are held against. Power tools register in a loop out of their own catalog, which is why they are absent from it. Both test modules and `registered_own_services()` went with the suite; the rule that `__init__.py` (and `minecraft.py`'s `minecraft_job`) is the authority stays in the note.

## Power Tools

- **The Power Tools count.** The note said 91 services until December 2026; the catalog (`POWER_TOOLS`) had grown to 102 with timed holds, `step`/`cycle`, `install_updates`, `set_polling`, `find_orphaned_references` and dashboard resources. Catalog consistency and the complete `rename_*`/`delete_*` families were asserted by `tests/test_power_tools.py`.
- **The via_device chain is somebody else's data, so nothing walks it by recursion.** Both walks were recursive. `alexa_media` reports every device as its **own** via_device, so the walk had no end: `RecursionError` on each of an Echo/Wyze/Ecobee household's devices, *after* writing some of the disables. `tests/test_power_tools_device_cycles.py` ran the old recursion into its `RecursionError` before pinning the new walk, and an AST check failed any future function that both mentions `via_device_id` and calls itself. It imported `power_tools` behind permissive stubs and **puts `sys.modules` back**: several test modules installed partial `homeassistant` stubs and whichever loaded first won a shared table, which is how the file passed alone and failed under `unittest discover`.

## "Show as"

- **"Show as" is one setting reached three ways, and each Power Tool takes the way the entity dialog takes.** `tests/test_device_types.py` drove the real admin-gated handlers against a registry and a `switch_as_x` flow that answered as Core's do (the helper hides the switch, its removal unhides it, the wrapper's options carry the source), copied from `switch_as_x/config_flow.py` and `entity.py`; `TestAnOverrideTheHouseCannotSee` held the template and safety refusals, and `tests/test_mcp_device_types.py`'s `TestTheOtherHalfOfASwitchIsAskedAboutToo` the pair check through the real dispatcher. The safety set was held equal to `signals.HOT_SAFETY_CLASSES` by a test of the same suite.
- **`show_switch_as`'s entity selector.** The note's line was written when the selector was brought in line with what its description and handler already accepted (the wrapper domains as well as `switch`).
