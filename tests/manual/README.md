# Demo panels and screenshots

Hand tools that need a real browser. **Nothing here gates a merge.** The check
that does is `tests/screens/walk.mjs`: it starts the brAIn demo panel below and
does the jobs a person does there (see `tests/screens/FEATURES.md`).

Playwright is preinstalled in a cloud session. Anywhere else:

```bash
npm install playwright        # once, at the repo root
export CHROMIUM_PATH=...      # only if Playwright can't find a browser itself
```

## `demo_panel.py` + `shoot-panel.mjs` — the docs screenshots

The screenshots on bruhautomation.com are the actual product, not mockups.
This is how they are made.

```bash
python3 tests/manual/demo_panel.py /tmp/brain-demo     # serves :8099
SHOT_DIR=shots node tests/manual/shoot-panel.mjs       # writes the PNGs
```

`demo_panel.py` points every path the panel reads at a scratch directory,
fills it with a plausible house (`demo_home.py`), and runs the **real**
`brain/panel/server.py`. `engine.run_claude` and `run_agent` are stubbed, so
no Claude process is ever spawned and no credential is needed — it is safe to
run anywhere.

`shoot-panel.mjs` captures each tab light and dark, plus one phone shot
because the two-row bar only appears under the breakpoint. It parks the
pointer off-canvas before each capture: a tab still under the cursor keeps its
tooltip open, and a tooltip in a docs screenshot reads as chrome.

**Re-run both after a UI change that alters what the docs show**, then convert
to webp at ~1440px for the site (`public/images/brain/`) and copy the three the
add-on README uses into `docs/images/`.

`shoot-docs.mjs` is the fuller set the website's brAIn pages use: every pane
under Home, Ask and House, light and dark, plus the humidity insight card, its
Refine and Share dialogs, the picture Share produces, and two phone shots.
The panes that need a real Home Assistant (ESPHome, Music Assistant,
Activity, Ideas, the Share dialog's dashboard list) are answered with the
fixtures in `docs-fixtures.mjs`. Convert to
webp at 1600px (780px for the phone shots) for the site's
`apps/brain/images/`, and copy the ones `brain/README.md` shows into
`docs/images/`.

```bash
python3 tests/manual/demo_panel.py /tmp/brain-demo
SHOT_DIR=shots node tests/manual/shoot-docs.mjs
```

### The house is meant to survive being checked

Every number in `demo_home.py` should hold up to a reader doing the
arithmetic, because the whole pitch is that brAIn's numbers are real. When
editing it:

- **The kWh add up.** The headline claim ("more than the fridge and freezer
  combined") must be true of the bars drawn underneath it.
- **The money divides.** 41 kWh at 28.6p is £11.73, so the card says £11.70
  and not a rounder number that would be wrong.
- **The tool calls are real calls.** `get_automation_trace` takes
  `automation_id`, not `entity_id` — a screenshot of a call that would have
  errored is worse than no screenshot.
- **The house is one house.** It is a 1930s British semi, so it has a loft, a
  garage and a utility room, and does not have a basement. Devices, tariff and
  household in `MEMORY_MD` are what the cards are describing.

## `shoot-all.mjs`

Screenshots every app at 390, 768, 1280 and 1920px, for a before-and-after
pair when a change touches layout (`docs/notes/ui-standard.md`).

```bash
SHOT_DIR=/tmp/before node tests/manual/shoot-all.mjs            # every app
SHOT_DIR=/tmp/after  node tests/manual/shoot-all.mjs --app print
```

It starts and stops the demo servers it needs and writes
`SHOT_DIR/<app>/<view>-<width>.png`. brAIn, Print, BRight and Task Manager
run on their demo panels; Minecraft, Bambu and Browser are the real panel
files served statically with the API answered from `shoot-stubs.mjs`, so a
reply shape that changes in a server has to change there too. BRUH Garden and
Cooking need an npm build and are not covered, and neither is Morph. Bambu's
3D view is blank unless `BAMBU_VENDOR` names a folder holding three.js.
