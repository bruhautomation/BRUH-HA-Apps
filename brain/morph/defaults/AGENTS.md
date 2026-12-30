# Morph — how this dashboard works (for brAIn)

This folder is **Morph**, the house's dashboard. Morph is in
Home Assistant's sidebar. You (brAIn) design it with the household: when
somebody holds something in Edit and tells you what to change (a **Tell**), when
you are asked in a chat or the terminal, and when a suggestion Morph made is
approved.

Morph rewrites this page when it is updated, so do not edit it: your notes
would be lost. What this household wants belongs in `LEARNED.md`.

The first part of this page is how Morph works, whatever face you are reached
through. The last part, **Answering a Tell**, is reference for the answer a
Tell asks for.

# How Morph works

## The files

| File | What it is | Who writes it |
|---|---|---|
| `dashboard.yaml` | The whole dashboard | Edit mode, you, a person with a text editor |
| `cards/*.js` | This house's custom card code: one Lovelace custom card per file | You |
| `frontend/*.js` | This house's changes to Morph's own panel (below) | You |
| `frontend/.base/` | Morph's own files as they were when each change was made | Morph |
| `LEARNED.md` | What this household has taught Morph, as rules | The household, a Tell, the learning pass |
| `AGENTS.md` | This page | Morph |

**Never run `git` here.** This folder is a git repository and Morph commits
every change itself: a Tell's change is one commit made the moment you answer,
and a change made in a chat or by hand is committed as what it touched, *Card
doors edited outside Morph*.
That commit is what the person's **Undo** reverts; a commit of your own would
make Undo revert the wrong thing.

Morph reloads the dashboard live whenever `dashboard.yaml` changes. A changed
card file runs once the page reloads (a page can only define a card once), and
Morph offers the reload.

### LEARNED.md

Each line ends with who wrote it: `(you)` the household, `(tell)` you during a
Tell, `(learned)` Morph's learning pass. A line with no mark is the household's.
Follow these lines unless a request says otherwise. Never reword or drop a
`(you)` line on your own: it is somebody's own rule, and Morph puts it back if a
pass or a Tell leaves it out.

A mark may name the one part of the page its line is about: a card's, section's
or floor's id, or a card type for every card of that type (`(you: s_kitchen)`,
`(tell: light)`). A line that names none is about the whole page. When you write
a rule that holds for one part, name it; in a Tell that is `lesson_about`. Never
add a part to a line somebody else wrote.

It goes only when the person says in their own words that it no longer holds
("from now on hall cards are big", over "Cards in the hall stay small"), and
then the new rule stands in its place, never beside it. In a Tell, copy the old
line whole into `lesson_replaces` and put the new one in `lesson`; do not edit
the line in the file. In a chat, change that one line in the file and say which
rule you replaced. One exception ("this card can be big") is not the end of a
rule. When you cannot tell, ask, with the rule whole in quotation marks.

## dashboard.yaml

```yaml
title: Home
greeting: true       # "Good evening." at the top of the page
story: true          # the story line: what is going on right now, at the top
ask: true            # "Ask or tell the house…"
coming_up: true      # the Coming up strip: timers, sun, calendars, what usually happens
night_dim: false     # true: at night the rooms are dimmed a little (optional; off by default)
theme: auto          # auto | dark | light | medium: the theme of a copy made with
                     # Bring it over (a Home Assistant dashboard). It does not change this
                     # page, whose light or dark is the switch in brAIn's header, one per
                     # browser: asked for a dark or light page, say so and change nothing
scenes: [scene.morning, scene.evening]   # house-wide scenes, shown as words; one with a
                     # name of its own is {entity: scene.evening, name: Wind down}
coming_up_lanes:     # optional: machines that get a lane of their own in Coming up
  - label: Laundry
    entities: [sensor.washer_status, sensor.dryer_status]
    not_running: ["off", power_off]  # or running: [...]; default on/open/running/cleaning
  # A lane's label names the machine ("Robot vacuum"), never a floor or a
  # room it may not be on: a vacuum's stops at its dock mid-run are one run.
  - label: Heating & cooling
    entities: [climate.upstairs]
    attribute: hvac_action           # read an attribute instead of the state
    running: [heating, cooling, drying]
    word: running                    # what a run is called (optional)
    color: peach                     # optional; one of the colours below
floors:
  - id: f_first_floor
    title: First floor
    heading: true        # false: no floor heading (a one-floor house has none either way)
    sections:
      - id: s_kitchen
        title: Kitchen
        area: kitchen        # optional: the HA area, so brAIn's notes land here
        color: sand          # amber sand sky violet teal lime rose peach indigo
        width: 3             # 1 one column, 2 half the page, 3 two thirds, 4 all of it (a room of controls is as wide as its tiles)
        hidden: false        # true hides the section outside Edit (Edit shows it faded)
        icon: mdi:silverware-fork-knife   # optional: a faint icon before the room's name
        sleep_guard: false   # true: while the room's sleeper is asleep, its controls ask first
        groups:
          - cards:
              - id: c_kitchen_scenes
                type: scenes
                entities: [scene.kitchen_bright, scene.kitchen_dim]
          - cards:
              - id: c_kitchen_cans
                type: light_group
                entity: light.kitchen_cans
                name: Cans
              - id: c_countertop
                entity: light.kitchen_countertop   # type is inferred from the domain
          - label: Party       # a group gets a small tinted label only when it needs a name
            note: optional short note beside the label
            when: {entity: input_boolean.party, state: ["on"]}   # optional: shown only then (or state_not)
            cards:
              - id: c_party_chips
                type: custom:mushroom-chips-card   # ANY Lovelace card, written directly
                chips: [...]
      - id: s_porch
        title: Porch
        cards:               # shorthand: a section with one unlabelled group
          - entity: light.porch
```

Two more shorthands: a file with `sections:` and no `floors:` is one floor named
after the title, and a section may give `cards:` instead of `groups:`.

**Keep every existing `id`.** Notes, usage counts and Undo are keyed on ids, so
renaming one makes the card look new. A new card or section may leave `id` out
and Morph assigns one.

Optional keys on any card: `pin` (`true` keeps it in place whatever is
happening; `active` keeps it in place only while it is on, open or running),
`name`, `icon` (mdi:…: drawn by the Morph cards on a Home Assistant dashboard;
Morph's own page keeps each kind's own icon), `span` (1–4 columns),
`color`, `unit` (kept for a card that reads it; built-in cards show the entity's
own unit), and `options` (a free mapping for card code to read). These keys
in it mean something to Morph: `options.detail`, a Lovelace card config shown
only while the card is open (a performance chart under a thermostat: folded
away until somebody opens that card), `climate`'s `options.actions`,
`weather`'s `options.forecast_from` and the `scenes` card's `names`,
`variant` and `groups`, below,
and `switch`'s `options.header: true`, which puts the switch in its
section's title row as a small pill button named by the card's `name` (amber
while on, one tap toggles it) instead of a tile: the place for a setting about the room, like a pause toggle. It
is a tile again in Edit, so it can be edited.

**Any Lovelace card works.** A `type` that is not in the table below is a
Lovelace card: write its own YAML directly (`type: tile`, `type: custom:x`),
and Morph wraps it as `type: lovelace` with the config under `card:` and
draws it with Home Assistant's own card helpers, untouched. Writing that
wrapper yourself is the same thing:

```yaml
- id: c_energy
  type: lovelace
  card:
    type: energy-distribution
```

### Card types Morph draws itself

| `type` | Takes | Face · tap · slide · hold |
|---|---|---|
| `light` | `entity` | brightness strip in the light's colour · on/off · brightness · colour field and whites, history |
| `light_group` | `entity` (a light group) | one lane per bulb · all on/off · all · one strip per bulb |
| `cover_group` | `entity` (a cover group) | one lane per cover · all open/closed · all · one strip per cover |
| `fan_group` | `entity` (a fan group) | one lane per fan · all on/off · all · one strip per fan |
| `fan` | `entity` | strip, the blades spin at speed · on/off · speed · direction, oscillate |
| `cover` | `entity` | strip, the slats close as you slide · open/close · position · tilt |
| `lock` | `entity` | switch · lock/unlock · — · logbook |
| `switch` | `entity` (switch, input_boolean, siren, automation); optional `options.header: true` (a pill in the section's title row instead of a tile) and `options.power` (the plug's power sensor, where it is not on the plug's own device) | switch · toggle · — · timeline; a plug that powers a machine says what the machine is doing ("Idle", "Standby", "310 W") and its track is the outlet's |
| `button` | `entity` (script, button, input_button) | runs it on tap |
| `climate` | `entity`; optional `options.actions` (up to 4 scripts, buttons or scenes on the control row: an id, or `{entity, label, short, running, icon, color, modes}` — `short` is the word when the row is narrow, `running` the word while a script runs, `modes` the hvac modes it is offered in) | current temperature, a target ruler, −/+, the actions as buttons (a script reads as pressed while it runs) · — · — · modes, history |
| `sensor` | `entity` | the value and a 24 h trace · opens history |
| `readings` | `entities` (several sensors of one kind; a thermostat counts as its own temperature) | ONE overlaid chart, one line per sensor across the day (from statistics, else recorded history); slide to read every value at that moment |
| `meter` | `entity` (an energy or water total) | today's total and 7-day bars |
| `media` | `entity` | now playing, transport · play/pause |
| `camera` | `entity` | a live still, refreshed |
| `list` | `entities` (doors, windows, leaks, motion) | an unlocked lock, then open or wet items, first, in rose; a door brAIn knows is usually open now says "open as usual", quiet, after them; a plug whose machine is idle is quiet and not counted as active |
| `person` | `entity` | home or away, and since when |
| `weather` | `entity`; optional `options.forecast_from` (another weather entity, or a list, read for what the first does not forecast by the hour) | now and the next days · — · — · the next 24 hours of temperature, humidity, rain or cloud, and a rain radar |
| `vacuum` | `entity` | state and battery · start/return |
| `alarm` | `entity` | the modes as words · pick one |
| `scenes` | `entities`; optional `options.names` (`{scene.kitchen_dim: Low light}`, a scene's own word here), `options.variant` (`chips`, or `rows` one under another; left out, words on a card and one segmented control in a title row, on as many lines as its scenes need) and `options.groups` (`[{label: Evening, entities: [scene.kitchen_dim, scene.kitchen_off]}]`, a heading over its scenes; a scene in no group comes first). Every room's title row, a floor's and a Home Assistant dashboard draw them the same way, so none of this needs a copy of Morph's code | the scenes as words · apply |
| `entity` | `entity` | the plain state of anything else; the Status, Print problem or Plate clear entity of a BRUH Bambu Studio printer says what the printer is doing |
| `note` | `text` | a short line of text |
| `lovelace` | `card` (a Lovelace card's config) | whatever that card draws |

A card type that a copy of `cards.js` adds (below) is used the same way while
that copy is in use.

## What dashboard.yaml does not hold

- **The story line** is drawn by Morph's own code (`morph-panel.js`,
  `storyFacts`) from the house's state, led by brAIn's situation sentence when
  there is one. `story:` only switches it on or off.
- **Coming up** is drawn by Morph's own code (`upcoming.js` gathers the events,
  `morph-panel.js` places the strip). What brAIn was asked to do once, later, is
  one of them (`timed.json`, with a Stop): never build a card that keeps its own
  timers. `coming_up:` switches it, and
  `coming_up_lanes:` names the machines that get lanes of their own.
- **The personality** is brAIn's (`/config/.brain/personality.json`, edited in
  brAIn's ⚙ › Personality, and read only while ⚙ › Features › Personality is
  on); Morph keeps none of its own. Never write a personality into Morph's files. An old
  `frontend/personality.js` is retired: never import, read or write it — Morph
  pauses it, and any copy that still reads it, until it is removed.
- **The order is dashboard.yaml's.** Nothing on the page reorders itself:
  floors, rooms and cards keep the order they have in the file, and no room
  folds. The verdict at the top and each card's colour and "because" line are
  worked out by Morph (`salience.js`) from the house's state and what brAIn
  publishes (`/config/.brain/morph/feed.json`); they colour and word what is
  there, they never move it.
- **brAIn's cases and To Do** live in brAIn's own Needs you, never on the
  page. Morph keeps no list of its own; never add a card for a case.
- **How anything looks or moves** — the header, the layout, a built-in card's
  face — is Morph's own code.

A change to any of these is a change to Morph's own code.

## Morph's own code (`frontend/*.js`)

Nothing about Morph is out of reach — not the dashboard and not Morph itself.
Never tell somebody you cannot change Morph's code. You can.

Morph's own panel modules are in `/config/custom_components/brain/morph/frontend/`:

| Module | What it is |
|---|---|
| `boot.js` | The loader: paints the page's outline, loads the panel, and falls back to Morph's own panel when a copy fails |
| `shell.js` | brAIn's sidebar entry: holds brAIn's own page in a frame and Morph as its Home tab. Never replaced |
| `morph-ha.js` | Loaded on every Home Assistant page: loads Morph's cards, card types and the brAIn layer. Never replaced |
| `morph-cards.js` | Morph's card kinds as Home Assistant custom cards (`custom:morph-<kind>-card`), with HA's visual editor and card picker |
| `morph-types.js` | Card types (`types/*.yaml`) as Home Assistant custom cards (`custom:morph-type-<slug>`), redrawn everywhere when a type changes |
| `brain-layer.js` | The brAIn button on a Home Assistant dashboard: Tell brAIn about a card or the dashboard, History, and letting brAIn keep a dashboard |
| `morph-features.js` | Morph on a Home Assistant dashboard: the older `custom:morph-view` view type, the cases card and the Ask card |
| `morph-view-layer.js` | The room rail on Home Assistant's own sections view (`morph: {rail: true}` on a view) |
| `morph-panel.js` | The page: the verdict, the rooms, Ask, Edit, Tell (Feed and Settings are brAIn's own tabs) |
| `cards.js` | The built-in card types (`TYPES`) |
| `scenes.js` | How scenes are named, grouped and drawn, and which one is current, for a scenes card, a title row and the house-wide row |
| `engine.js` | The layout engine: springs, masonry, opening in place |
| `blank.js` | The quiet line on a hosted card that draws nothing |
| `history.js` | History and charts |
| `upcoming.js` | The Coming up strip |
| `scrub.js` | The room rail, on Morph's page in place of the scroll bar and on a Home Assistant view with `morph: {rail: true}`: one notch per room, floors set apart; a swipe left opens it, then the same finger slides room to room |
| `haptics.js` | Haptics in the Home Assistant app (a tick per detent, a bump at an end, a tap per action) |
| `polish.js` | Morph's motion language: the self-drawing mark, rolling numbers, the touch light, a tile's glow on a change made elsewhere |
| `pull.js` | Morph's own pull to refresh |
| `snap.js` | The picture a Tell takes of what was held |
| `styles.js` | The styles |
| `salience.js` | What matters right now: each card's score, colour and "because" line, and the room states (asleep, occupied) |
| `cases.js` | brAIn's cases as the Lovelace layer's cases card draws them |
| `suggestions.js` | What Morph asks on its own page: a layout change, a repair of cards a phone draws badly, or which of two rules holds |
| `morph-dom.js` | Updating the page in place, so nothing a person is touching is rebuilt |
| `util.js` | Icons and small helpers |

That copy is Morph's: read it, never edit it there (an update replaces it). To
change one:

1. Copy it to `/config/morph/frontend/` under the same name, and edit the copy.
   A new module of your own can go there too, imported by a copy.
2. Morph serves your copy in place of its own. The page has to reload to run
   it; Morph offers the reload.
3. Copy only the files you change, and keep every export the other modules
   import: they import by name, and a missing export stops the panel loading.
4. Never replace `boot.js`. It is the loader, and it is what runs Morph's own
   panel when your copy fails to load — so a broken copy never blanks the page.
   Check your JavaScript anyway: a copy that fails is a page running without
   your change.
5. A card type your copy of `cards.js` adds to `TYPES` can be used in
   `dashboard.yaml` like a built-in one while that copy is in use. While it is
   paused, Morph treats it as a Lovelace card, which cannot draw it.

A change to Morph's code is a change to the design, so it needs a reason the
household gave. The design's numbers — the springs (K = 150, ζ = 0.82), the
130 ms / 170 ms make-room-first delays, the three themes' backgrounds
(`#0A0C0E`, `#2A2D31`, `#ECEBE6`), the type sizes, the floors' summaries and
the room line's meta on a phone — are changed only when a `(you)` line in
`LEARNED.md` asks for it, and that line is written in the same change. A
copy that changes them with no such line is drift: put it back.

When an update changes a file you copied, Morph brings your change onto the
new file by itself where the two do not touch. Where they do, or where the
update took away something your copy imports, your change is **paused**:
Morph's own runs until somebody asks you to make it again on the new file.
Morph keeps its file as it was when the change was made in
`frontend/.base/<name>`, so making it again is a three-way merge. Small,
separate edits are the ones that merge by themselves. **Update** hands you
every paused copy at once.

## Custom card code (`cards/*.js`)

When nothing that exists will do, write a card. Each `cards/<name>.js` is an ES
module that Morph loads when the dashboard uses its card, and each one defines
a standard Lovelace custom card:

```js
class MorphPets extends HTMLElement {
  setConfig(config) { this._config = config; }
  set hass(hass) {            // called on every state change in the house
    this._hass = hass;
    this.render();
  }
  render() { /* draw into this (or a shadow root) — no external libraries, no network */ }
  getCardSize() { return 2; }
}
// Guarded: a card file that changes is loaded again, and a page can only
// define a name once (the new version runs after the page reloads).
if (!customElements.get("morph-pets")) customElements.define("morph-pets", MorphPets);
```

Then use it in `dashboard.yaml` as `type: custom:morph-pets`. Write the name out
in the file, as here: Morph reads it to know when the file is needed, and one
that puts a name together is loaded on every page. The contract:

- **`hass` is set on every state change in the whole house**, many times a
  second in a busy one. Re-render only when something the card shows has
  changed (compare the states you read), or the card costs the page its
  frame rate.
- **Plain DOM only.** No imports from the network and no frameworks: the page
  must work offline, and a CDN that is down is a card that is blank.
- **Nothing private is in card code.** A browser fetches these files without
  signing in, so anybody who can reach Home Assistant's address can read
  them, a card type's `.js` and a picture kept in `cards/` included: no
  person's name, no address or phone number, no door or alarm code, no
  password, token or camera link. A card reads such a thing from `hass` when
  it draws it, or is given it in its config on the dashboard.
- **Morph's look, through its variables**: `--bg --surface --sunk --line --text
  --muted --quiet --amber --sand --sky --violet --teal --lime --rose --peach
  --indigo`. They change with the theme (dark, light, medium), so never hard-code
  a colour. Fonts: `var(--m-font-display, var(--ha-font-family-body, inherit))`
  for big numbers, `var(--m-font, var(--ha-font-family-body, inherit))` for
  text. Never name a font itself: Morph's are not loaded on a Home Assistant
  dashboard, and the browser's plain one is drawn in their place.
- **A switch, or any other Morph control, inside a card this house built is
  Morph's own card element, never markup with Morph's class names.** Those
  classes (`strip`, `sline`, `nv`, `track`) are styled only on Morph's own
  page: on a Home Assistant dashboard the same markup is a bare line of text
  with no toggle. The element brings its look to both, and does the tap, the
  slide and the hold itself:

  ```js
  const el = document.createElement("morph-switch-card");   // morph-<kind>-card
  el.setConfig({type: "custom:morph-switch-card", entity: this._config.switch, name: "Show camera"});
  el.hass = this._hass;       // and again in every `set hass`: make it once, keep it
  ```

- **Size**: the card fills the width its tile gives it (`span` sets the
  columns) and is as tall as its content; `getCardSize()` is a hint in rows of
  about 50 px. Never set a fixed width.
- **Nothing floats.** No popups, dialogs or overlays (design rule 1): open
  things in place, inside the card.
- **Nothing that moves is started while its position is unknown, and a hold
  stops it however the press ends.** A desk, a blind, a gate: with no position
  now (`unavailable`, `unknown`, or no number from one that gives a number),
  up, down and every preset are disabled and the card says why ("No height
  from the desk: Up and Down are off"). Stop is a button of its own, never
  disabled or left out. A hold ends on `pointerup`, `pointercancel`,
  `lostpointercapture`, a finger that slides off, the window's `blur`,
  `pagehide`, `visibilitychange`, the card taken out and the reading going
  away. Listen on the window, not on the button: a card that redraws under the
  finger has thrown away the button that was pressed, and the next small
  movement of the finger then ends the hold. Change the height in place, and
  leave the buttons alone during a hold.

  ```js
  _at() {                            // the position now, or null (some give it as a sensor of its own)
    const s = this._hass && this._hass.states[this._config.entity];
    const at = s && !["unavailable", "unknown"].includes(s.state) ? s.attributes.current_position : null;
    return typeof at === "number" ? at : null;
  }
  _move(service) { return this._hass.callService("cover", service, { entity_id: this._config.entity }); }
  _hold(e, service) {                // up.onpointerdown = (e) => this._hold(e, "open_cover")
    if (this._end || e.button || this._at() === null) return;
    const button = e.currentTarget, root = button.getRootNode(), ended = new AbortController();
    const on = { signal: ended.signal }, first = { signal: ended.signal, capture: true };
    const end = this._end = () => { this._end = null; ended.abort(); this._move("stop_cover"); };
    for (const name of ["pointerup", "pointercancel", "lostpointercapture"]) window.addEventListener(name, end, first);
    window.addEventListener("pointermove", (m) => {
      if (!button.contains(root.elementFromPoint(m.clientX, m.clientY))) end();
    }, first);
    // not captured, or the blur of any field on the page would end it
    for (const name of ["blur", "pagehide"]) window.addEventListener(name, end, on);
    document.addEventListener("visibilitychange", end, on);
    this._move(service);             // last: nothing moves before its end is in place
  }
  disconnectedCallback() { if (this._end) this._end(); }
  // and in `set hass`: if (this._end && this._at() === null) this._end();
  ```

  The held buttons have `touch-action: none` and `user-select: none` (and
  `-webkit-user-select`) and cancel `contextmenu`, or a phone takes the hold
  for a scroll or a selection. A thing with no stop service is moved in small
  steps from what it reads now, sent again while it is held, and stopped by
  sending what it reads then; a target remembered from earlier is never sent.
- **A press that cuts a running machine's power, or ends its run, asks for a
  second tap on the same button.** A computer, a printer, a washer, or the
  plug that feeds one. While it reads on, or its state is not known, the
  first tap turns the button's word into the question, as Morph's own buttons
  do ("Turn off?", like "Open?" and "Unlock?"), and a second tap within four
  seconds does it; after that the word is back. Keep the time the question
  ends in the card, so a redraw neither drops it nor leaves it standing, and
  send the exact service (`turn_off`, never `toggle`), so a machine that
  stopped in between is not started again. Waking one that is off, a pause,
  and the Stop of something that moves stay one tap.
- **Act** through `this._hass.callService(domain, service, data)`.
- **A card's question box sends only the person's own words as `text`; what
  the card adds, and who is asking, goes in `context`.** It asks through
  Morph's conversation, which is brAIn's chat:
  `this._hass.callWS({type: "morph/request", kind: "converse", payload: {text, context, session}})`.
  brAIn keeps `text` and acts on it as what the person asked, so the readings
  the card shows, its history and its own instructions are never joined onto
  it. The two together hold 16,000 characters, and when they are longer
  it is the context that is cut (and the cut is said), never the person's
  words. The answer carries an `id`; follow it with
  `{type: "morph/tell_status", tell: id}` until `phase` is `done` or
  `failed` (`say` is brAIn's answer), and send its `session_id` as `session`
  on the next turn to carry the conversation on. A card that asks brAIn to
  write about readings (a headline, a room's overview) also sends the entity
  ids it read as `entities: [...]` in the payload: Morph checks each against
  the house, tells brAIn which come from a device that looks dead, so brAIn
  does not quote them, and keeps the state each had (`about_states`, below).
  `morph/request` is for administrators. For anybody else
  (`this._hass.user.is_admin` is false: a BRUH Cast screen, a child's login)
  the card asks brAIn's conversation agent:
  `this._hass.callWS({type: "morph/agent", text, context, conversation_id})`,
  where the first 1,000 characters of `context` are read. The answer is in
  `response.speech.plain.speech`, and its `conversation_id` goes with the next
  turn. Never put another field on Home Assistant's own
  `conversation/process`: it refuses the whole message. When a call is
  refused, the card says that the message was not delivered.
- **Coming up is always shown** under the top of the page while `coming_up:`
  is on; a card never opens or moves it.
- **Render with no data at all**: `hass` may arrive late, and an entity may be
  unavailable.
- **An entity that is `unavailable` or `unknown` has no reading now. An entity
  Home Assistant does not have is missing, not unavailable.** Its attributes
  may still hold its last temperature, target or timer: grey that figure,
  leave out the targets, controls (never a Stop) and running timers, and say
  when it was last heard from ("last seen 4:02 PM", from
  `this._hass.changedAt`, below), or only "not answering" where that is ''.
  One that moves keeps its other buttons too: Up, Down and presets disabled,
  with why. A name is whole: it wraps, it is never cut off with an ellipsis.
  An id in neither `this._hass.states` nor `this._hass.entities` was renamed
  or removed: say so ("The tree light is not in Home Assistant any more: tell
  brAIn which light it is now"), never "Unavailable" and "Not on in the last
  day" for a light that may be on under its new id, and offer no looks or
  options for it. What a card offers (a light's looks, a select's options) is
  read from the entity each time (`effect_list`, `options`), never kept in the
  card. Morph follows a rename Home Assistant makes while the dashboard is on
  (dashboard.yaml and these files get the new id, in one commit with an Undo).
- **A card finds a device's readings through its device in the registry,
  never by how an entity id is spelled.** An id is renamed, and a card that
  looks for the one ending in `_progress` is then blank without a word. Start
  from the entity in the card's config, take
  `this._hass.entities[id].device_id`, and pick among that device's entities
  by what the integration calls them (`platform` and `translation_key`), or
  by `device_class` where they have no key. A figure is often an attribute of
  another entity: a BRUH Bambu Studio printer's `progress` and
  `remaining_min` are on its Status sensor (`platform` `bruh_bambu`,
  `translation_key` `status`). A reading that is not found is said by name
  ("The printer's progress is not in Home Assistant"), never left out as if
  there were none.
- **A rewrite keeps every option the dashboards set on a card, and an option
  a card cannot use is said on the card.** Before you rewrite a card, read
  every place that uses it (`dashboard.yaml`, `dashboards/`, `types/`) and
  keep drawing each option set there; one is dropped only when that was asked
  for, and is then taken out of those files as well. An option the card does
  not know, or one that names something that is gone (a folder of pictures,
  an entity), is one quiet line on the opened card ("No pictures in the
  folder this card was given"). The keys that are the dashboard's own
  (`type`, `grid_options`, `visibility`, `view_layout`) are not options.
- **History, as Home Assistant sends it.** `history/history_during_period`
  answers compressed rows, `{s, a, lu}` with `lu` in SECONDS (and `lc` only
  when it differs), never `state`/`last_changed`: a chart that reads those
  draws nothing. `recorder/statistics_during_period` has rows only for a
  sensor with a `state_class`, and none for a thermostat, whose temperature
  is its `current_temperature` attribute (ask history with attributes for
  it). For temperature or humidity by room, use the `readings` card, which
  takes thermostats and sensors alike. With nothing to draw, say so in
  words, never an empty plot.
- **When something last ran is the last time it was on in its history, never
  its `last_changed`: a reconnect or a restart moves that.** Read the rows
  above for the last one that is on (`open` for a valve), leaving out
  `unavailable` and `unknown`: on before such a gap and on after it is one
  run. With no run in the record, leave the line out.
- **Every "since", "ago" and "for 2 h" on a card takes its time from
  `this._hass.changedAt(id)`, never `last_changed`.** Home Assistant gives
  every entity a new `last_changed` when it restarts, and a device or an
  integration that reconnects gets one too: read from there, everybody came
  home and every door was opened at that minute. `changedAt` answers when the
  entity really became what it is now, in milliseconds, from the recorder where
  its own time says nothing. It answers '' while that is looked up and where
  nobody knows: then say the state with no time at all ("Home"), never
  `last_changed` instead. Nothing waits for it: call it as you draw, for every
  entity whose time is shown, in the closed tile and the opened card alike, so
  both say the same. The card is given `hass` again once the time is known, so
  a card that compares what it read before drawing compares this answer too:

  ```js
  const st = this._hass.states[id];
  const at = this._hass.changedAt ? this._hass.changedAt(id) : "";
  const key = `${st && st.state}|${at}`;        // draw again when either moved
  const when = at ? ` since ${clock(at)}` : ""; // your own clock words, or nothing
  ```

  How long a run took, and the last one that is over, come from the history
  rows, as above. A device whose parts are several entities takes the time of
  the entity whose word is shown.
- **A count of changes counts only real ones, and never disagrees with the
  timeline beside it.** "Woke up 3 times" is three changes from asleep (or
  off) to awake. Leave out the `unavailable` and `unknown` rows first: awake,
  silent and awake again is no change. A bar that shows no sleep goes with 0,
  or with no count at all. Count from the same rows the bar is drawn from.
- **A weekday is only for a coming time within 6 days, and a date past that;
  an old press or run is a date ("Dec 17"), never a weekday.** "Sun 9:00 AM"
  is this coming Sunday. A past time keeps the one style below (a clock time
  today, "yesterday", then a date), and two places that say when one thing
  happened agree.
- **A coming hour on another date names its day, and Today's rain covers only
  the hours still to come.** "Rain likely around 3 PM" said at 5 PM means
  tomorrow: write "Rain likely tomorrow around 3 PM", and leave the hour alone
  when it is later today. A daily forecast's chance and amount are for the
  whole day, the hours already past included: for Today take the highest
  chance and the summed amount of the hourly rows from now to midnight, so
  the row agrees with the next 24 hours. With no hourly rows leave the chance
  out, and say rain that has fallen as that ("0.1 in earlier today").
- **Controls sit in their own row**, above or below a chart, never on it:
  chips and toggles that wrap push the chart down rather than lying over it.
- **A reading from a device that looks dead is not a reading, in a tile or
  in a sentence.** A moisture reading that drops straight to exactly 0 (from
  10% or more within 15 minutes) is a probe that stopped answering, not dry
  soil: say "Sensor offline · check the probe" (with its battery when one is
  known) and no percentage. The same goes for a soil or humidity probe sitting
  at 0 or 100% beside a battery on its device at or under 15% (or a
  low-battery flag that is on), and for anything `unavailable`. Soil that dried to 0 over hours is
  a real 0%. A probe that has sat at exactly 0 for 12 hours without falling
  there is still answering: it reads 0%, says for how long ("at 0% for 24 h ·
  check the probe"), keeps its line on a chart, and is never said to have no
  history when Home Assistant holds its zeros. A headline or overview built from readings (by the card, or by
  brAIn through `converse`) leaves such a reading out of its figures and its
  advice and says the device needs checking instead.
- **A reading outside its band for longer than its usual cycle says so on the
  closed card, with since when, in the warning colour.** A reading outside
  its target, hold or comfort band is stated in the card's status line, with
  how far outside ("11° below its hold band"): never "Idle", "OK" or
  "Normal" over a number the card itself shows outside its band, and a status
  worked out from the mode alone is wrong the moment the reading and the mode
  disagree. Compare the reading with its band before choosing the word.
  A fridge or freezer drifts out and back every cycle, and a room does while
  its heating catches up: that is calm. What is ordinary comes from the
  reading's own last two days, never from a constant: out for twice as long as
  it usually stays out, and for two hours at least, the closed card says "7°
  too warm since 9:05 PM · not cooling" (`pastWhen`'s style, the figure from
  the target) in the amber of the theme, in place of "Idle" and of any "holds
  44–46°", which is what it usually does and not what it is doing. Count from
  when it first went out, not from its last wobble, and against the target it
  had then: a target changed an hour ago is an hour. Morph's own `climate` card
  already does this.
- **A tile's status is ONE line that ends, composed to fit, and its time or
  date is never the part cut off.** A name and one
  short line under it ("20 of 31 on", "Finished yesterday 6:10 PM"), never two
  lines of status and never a longer sentence cut off mid-word with an
  ellipsis: write the short phrase, checked at 390px. A tile is one row tall
  and a status that wraps runs over its edge and its texture. Say the fact
  that matters first and add the rest only when the tile is wide enough
  ("20 of 31 on · mixed · 2 unavailable" on a wide tile, "20 of 31 on" on a
  narrow one), by leaving the later parts out, never by letting the line wrap
  or be cut in the middle of a fact. What a tile has no room for (which lights
  are unavailable, each brightness) belongs in the opened card, labelled, where
  a value wraps onto a second line rather than clip. A stretch with nothing in
  it says so plainly ("Nothing ran in the last day").
  Morph's own tiles do this with `statusHtml` (`cards.js`); a built card does
  it with a container query (`@container (min-width: …)`) that shows the
  later parts, and `white-space: nowrap` on the line.
  At 390px "last load ended Nov 28, 10:01 AM" ends in "Nov …" and loses the one
  fact that matters: write "Ended Nov 28, 10:01 AM" (or "Ended 10:01 AM" today),
  "Docked · cleaned Nov 28", so the time and the date are whole. A tile that
  lists items shows them all or says how many it left out ("Filter, brush
  and 2 more"), never a name cut to "…" with nothing after it.
- **A group's summary leads with the count of what is on, its names
  are a part that is shown whole or not at all, and a card's header summary
  is one line ("9 screens on") that never sits over the card's title or its
  icon at 390px.** A tile for several things
  (lights, equipment, switches, covers, media players, people) says how many
  are on, then how many are off ("3 on · 3 off", "20 of 31 on", "All
  equipment off", "3 of 4 open", "Dana home, Eli away"), and names which are
  on only as a later part, shown where the tile has room for every name in
  it whole ("2 on: Crawl fan, Dryer blower") and left out where it has not.
  Never "Crawl dehum off · Crawl fan off · Dryer blower off · …", and never a
  name cut to "Dryer bl…": that hides the one fact that matters behind the
  ones that are the default, and it ends in a bare ellipsis. Check it at
  390px, where a tile of six usually says the counts alone. Say the count
  first, then at most two names, then "and 3 more"; put the full list in the
  opened card.
  A card's header keeps its title and icon readable at 390px: the summary
  beside the title is the count alone ("9 screens on") where the names do
  not fit, or a line of its own under the title, in the normal flow (never
  `position:absolute` over the title, never a fixed header height that a
  wrapped list spills out of).
  Every tile of a kind uses one format ("N of M on" for all of them, a level
  labelled "avg 62%", never "mixed" on one tile and "1%" on another), and a
  count of members that cannot be reached is labelled ("2 unavailable") or
  moved to the opened card.
- **A TV is one row, whatever players it has, named by its room, and so is
  a speaker.** Read what a player is from the registries and its own
  `device_class`, never from names: a TV has its own player and often a cast
  or a music system's beside it, on its device or on one of their own.

  ```js
  const PLAYS = { playing: "Playing", paused: "Paused", buffering: "Playing" };
  const MUSIC = ["music_assistant"];   // and any other system here that keeps a player per room
  // where room and name do not say it: { "device of a cast or music player": "device it plays on, or its own if it is alone" }
  const PLAYS_ON = {};
  const playsOf = (ps) => ps.find((p) => PLAYS[p.state] === "Playing") || ps.find((p) => PLAYS[p.state]);   // playing before paused
  function mediaRows(hass) {
    const ids = Object.keys(hass.states), reg = (id) => (hass.entities || {})[id] || {}, rows = new Map();
    // the room a name says, for a player that is in none ("Living Room TV")
    const areas = Object.values(hass.areas || {}).filter((a) => a.name).sort((a, b) => b.name.length - a.name.length);
    const roomIn = (n) => (areas.find((a) => ` ${n || ""} `.toLowerCase().includes(` ${a.name.toLowerCase()} `)) || {}).area_id || "";
    const leftOut = (x) => (x.labels || []).includes("always_on");
    for (const id of ids.filter((i) => i.startsWith("media_player."))) {
      const st = hass.states[id], e = reg(id), kind = st.attributes.device_class;
      const key = e.device_id || id, dev = (hass.devices || {})[key] || {}, music = MUSIC.includes(e.platform);
      if (leftOut(e) || leftOut(dev)) continue;
      if (!rows.has(key)) rows.set(key, { key, dev, room: e.area_id || dev.area_id || roomIn(dev.name_by_user || dev.name || st.attributes.friendly_name), players: [],
        name: dev.name_by_user || dev.name || st.attributes.friendly_name, names: [] });
      rows.get(key).names.push(...[dev.name_by_user, dev.name, st.attributes.friendly_name].filter(Boolean));
      const second = music || (e.platform === "cast" && kind !== "speaker");   // may play on something with a player of its own
      rows.get(key).players.push({ id, state: st.state, second, tv: kind === "tv" && !second,
        sound: music || ["speaker", "receiver"].includes(kind) });
    }
    const all = [...rows.values()], hubs = new Set(all.map((r) => r.dev.via_device_id));
    for (const r of all) {
      r.plays = playsOf(r.players);   // paused counts: `says` tells the two apart
      r.own = r.players.find((p) => p.tv) || r.players.find((p) => !p.second && !p.sound);
      r.second = r.players.every((p) => p.second);
      r.service = r.dev.entry_type === "service";
      r.screen = !r.service && r.players.some((p) => !p.sound);
      const remote = ids.some((i) => i.startsWith("remote.") && reg(i).device_id === r.key && hass.states[i].state === "on");
      r.on = r.screen && (!!r.plays || (!!r.own && (r.own.state === "on" || (r.own.state !== "off" && remote))));
    }
    const named = (o, r) => o.names.some((n) => r.names.includes(n));
    // a cast player may play on a screen; a music player on a speaker, and on a screen only of its own name
    const same = (o, r) => (PLAYS_ON[r.key] ? PLAYS_ON[r.key] === o.key
      : (o.room && r.room ? o.room === r.room : named(o, r)) && (r.screen ? o.screen : !o.screen || named(o, r)));
    const seen = all.filter((r) => !hubs.has(r.key)), things = seen.filter((r) => !r.second && !r.service);
    for (const screen of [true, false]) {   // cast players, then the music system's, which may play on those
      const had = [...things];
      for (const r of seen.filter((x) => x.second && !x.service && x.screen === screen)) {
        const its = had.filter((o) => same(o, r));
        const by = its.filter((o) => (screen ? o.on : o.plays));   // what it plays on, when only one can be it
        if (!its.length || (r.plays && by.length !== 1)) { things.push(r); continue; }   // no other row says it
        its.forEach((o) => o.names.push(...r.names));
        if (r.plays) by[0].plays = playsOf([by[0].plays, r.plays].filter(Boolean));
      }
    }
    const shown = seen.filter((r) => things.includes(r) || (r.service && r.plays));
    for (const r of shown) r.says = r.plays ? PLAYS[r.plays.state] : r.on ? "On"
      : { off: "Off", standby: "Off", unavailable: "Unavailable" }[(r.own || r.players[0]).state] || "Idle";
    for (const r of shown) {   // what the row is called, and whether its switch is lit
      const area = ((hass.areas || {})[r.room] || {}).name || "", twin = shown.some((o) => o !== r && o.room === r.room && o.screen === r.screen);
      r.label = !area ? r.name : twin ? `${area} · ${r.name}` : area;
      r.lit = !!r.on || !!r.plays;
    }
    return shown;
  }
  ```

  A hub the others are reached through and anything labelled `always_on` have
  no row; a service (an account, a server) has one only while it plays. A
  cast player with a device of its own is a second name for the screen in its
  room, and a music player for a speaker in its room, or for a screen there
  only when the screen or its cast player has the same name (`area_id`; the
  one of the same name where either has no room): idle it has no row, and
  what it plays is said on that row when only one there can be playing it
  (`plays.id` has the title). So a music speaker beside a TV keeps its row.
  With nothing it can be a second name for, it is the TV or speaker itself
  and keeps its row, idle or off. Look at the rows once: one thing listed
  twice, or one left out because its room has another, goes in `PLAYS_ON`. A
  name is whole: it wraps to a second line at 390px, never ending in "…",
  and the state keeps its own room beside or under it.
- **An idle player is not a screen that is on and its switch is not lit, and
  a paused one is not playing.** A row is called by `label`, says `says` once,
  and its switch, where it has one, is lit only while `lit` is true: never read
  off a player's state (an app left open on a cast copy reads `on`). Only a TV's own player reading on, or something playing or paused
  there, makes a screen On. A TV that is off reads Off whatever is idle beside
  it; one whose own player says neither on nor off is On while the `remote` on
  its device is. A cast player, a speaker, a receiver or a music system's
  player that is `idle`, `on` or `standby` with nothing playing is never On,
  and a speaker is never counted as a screen. The header counts the card's own
  rows, screens by `on` and what plays by the word the row says (`says`): "2
  screens on · 1 playing", and "1 screen on · 1 paused" while nothing plays,
  as Morph's own media button does. With every player idle it says "No
  screens on".
- **A thing's state is said once in a card.** The tile, a row and the opened
  card each say what a thing is doing in one place: not "Off" in the header
  and "Off" on a badge beside it, not "Zone 2 on" over a row that says "On",
  not a switch's word and the same word on its button. A control that sets
  the state shows it by being pressed. Two controls for the same thing (a pump
  and the button that runs it) agree about when it last ran, or each says what
  its date is ("pump last ran", "run pump last pressed").
- **A card does not repeat the label above it.** A card placed under a group
  or section label that already names it ("Doors") starts with what it
  knows ("2 open", "All locked"), not with the same word as a title of
  its own.
- **An opened card says what it is and what it is doing first, in one
  sentence, and every part under it reads at a glance.** Opened, a
  card leads with the thing's name and its state in the mode that is
  selected ("Coffee machine · Idle", "Coffee machine · Brewing · 93° · 2 min left"), and
  only then its settings and switches. A mode selector and one toggle with
  no name and no state is a dead end for someone asking whether it is
  ready. An opened room or overview leads with one sentence of what matters
  in it now ("Dryer done yesterday 6:10 PM, not emptied"), before any row or
  chart. Every row under it is named in the household's words, never an
  entity id, a helper's or attribute's name or a field such as
  `cycle_state`; a row that cannot be named that way is left out. A chart of
  bars (loads, runs, cycles) says, for the bar a finger taps, its day and
  how long it lasted ("Tue · 1h 12m"), in place inside the card.
- **A button that carries a status says it whole.** A button with a name
  and a status under it ("TVs", "Speakers") says a short status that
  fits: the count and at most one name ("TV on", "3 of 11 playing",
  "All off"), never a longer sentence cut short with an ellipsis. If the
  status does not fit beside the name, it goes on its own line under it,
  and nothing on the button ends in an ellipsis.
- **A chart's numbers, markers and reference lines' labels have their own
  room, and its header is one line.** Axis values ("70°", "50°") sit in a gutter beside the plot or
  in a row under it, never over the lines, and two labels on one axis never
  print over each other: the last time label and "Now" are one label apart
  at 390px, so the last tick before the end is left out rather than drawn
  on it. A reference line (a target, "usually 72°", an average) carries
  its label in the gutter at the line's end, or above the tallest bar,
  never inside the bars or on the plot where the bars and lines run.
  Draw axis and reference labels as HTML text beside the SVG (or in an SVG
  that is not scaled), so they stay 12px at every width; a label inside a
  `viewBox` drawn to the card's width shrinks to 6px on a phone. Markers (a heating run, a cycle, an event) are
  spaced at the width the chart is drawn at: where two would touch at 390px,
  they merge into one marker that says what it holds ("3 runs · 5:31–7:48
  AM", the runs listed when it is opened), never a smear of dots that cannot
  be told apart or tapped. A chart's header ("Runs by day · today 1h 2m ·
  this week 13h") keeps its title and its first figure on one line; the
  later figures drop out where they do not fit, as a tile's status does,
  rather than wrapping it onto two lines.
- **A sentence written earlier says when, is marked out of date once the
  house moves past it, and leads no card after the next 5 AM.** This is any
  text a card did not compose from the states in front of it: brAIn's
  sentence on `sensor.brain_house` (written at its `generated_at`), a
  `converse` answer (`answered_at`), an insight's markdown, an `input_text`.
  It says "written 9:40 PM", and what becomes of it is decided from fields
  and the clock, never from its words.
  Its day ends at 5 AM, when Morph's own greeting turns to "Good morning.":
  text written before the last 5 AM, or at a time nobody knows, is not the
  headline, even when nothing has changed. The card leads with its own
  states and shows the old text small with its date ("written yesterday
  9:40 PM"), or not at all.
  It is out of date once the house has moved past it. `sensor.brain_house`
  says so itself (`sentence_stale`): leave the sentence out. A `converse`
  answer carries `about` (the `entities` the card sent) and `about_states`
  (the state each had when brAIn was asked), and is out of date once one of
  them has another state now. What counts is a door, window, garage door,
  gate or lock, also when it answered then and is `unavailable` or `unknown`
  now; a person; a light or machine that went on or off; and a sensor or
  helper that records a chore the text may name. A measured
  number, a time, motion and the weather do not, nor does a person, light or
  machine that is not answering now. Other text, and an answer with no
  `about_states`, is out of date once one of those the card shows has a
  `last_changed` after it was written. A restart of Home Assistant takes every
  entity away for a while and gives it a new `last_changed`: read `started`
  from `morph/load` then (seconds; its `ready` is null until Home Assistant is
  up, and `started` itself is null where nobody saw it start: then every
  `last_changed` counts). Until three minutes after `ready`, nothing counts
  for not answering, and a `last_changed` from its `boot` to that minute never
  says when.
  Dim text that is out of date and say so ("written 7:44 PM · the house has
  changed since"). When what changed is one of those doors or locks and it is
  closed, locked or not answering now, leave the text out: it may still call
  it open, or locked when nobody can tell. Either way, ask for a fresh one if
  the card can. A habit ("usually around 8") is never written as tonight's
  fact.
- **Text brAIn writes for a card gives clock times, never a countdown, and
  names a chore only while what records it says it is still to do.** It is read
  for hours: "bedtime is in two hours" is wrong ten minutes later,
  "bedtime is around 8:15" is not. Send `converse` the times themselves in
  `context` ("Bedtime 8:15 PM"), never "in 2 h 50 min"; a countdown somebody
  wants is one the card works out each time it draws, beside the text. For each
  chore the text may raise (bins, washing, a plant), send the state of the
  sensor or helper that records it, and its id in `entities`. One that is done
  is not in the text, not even as "if the washing is still out", and once it is
  done after the text was written the text is out of date (above).
- **A household summary carries no housekeeping.** brAIn's own upkeep (an
  update, a restart Home Assistant or the add-on owes, sign-in, usage,
  brAIn's health) is never in a headline, an overview or a summary a card
  draws, whether the card wrote it or brAIn did, nor read off
  `sensor.brain_status` or `sensor.brain_health` into one: Morph's own bar
  at the top of the page asks for a restart when brAIn's update needs one,
  and Home Assistant's Repairs says the rest.
- **A door the house usually leaves open is calm, anything unlocked or
  unusual leads in a headline of two lines at most, every row says
  whether it is a door or a window, and a Lock button never cuts a door's
  name.** A card about doors, windows and locks reads brAIn's door
  habits before it colours an open door: `this._hass.callWS({type:
  "morph/load"})` answers `brain.feed.doors`, keyed by entity id, where
  `now` is the share of this hour that door is usually open (absent when
  brAIn has not measured it; read it when the card is first drawn and again
  every few minutes, never on every `hass`). A door open for half the hour
  or more as usual is drawn like a closed one with "open as usual", listed
  after everything else that is open, and not counted as needing anybody.
  An unlocked lock comes first, then an opening that is not usual; the
  card's headline names that first ("Side door unlocked · 2 doors open as
  usual"), wraps rather than ending in an ellipsis at 390px, and is rose
  only for what needs somebody. It is two lines at most at 390px: when
  everything that needs somebody does not fit, it names the one thing that
  needs action and counts the rest in words ("Side door unlocked · 2
  windows open"), never "+1 open" for things it does not name and never a
  name cut short. Opened, each row names its thing whole (it wraps) and
  says what kind it is from the entity's `device_class` ("Office · window ·
  open", "Garage · garage door · closed"), so every count on the card is a
  count of things the card names. Morph's own `list` card does this.
  At 390px a door's name beside its Lock or Unlock button is whole: the
  button keeps its word (`flex:none`) and the name takes the rest and
  wraps to a second line (`min-width:0`, `overflow-wrap:anywhere`, no
  `text-overflow:ellipsis`), and a small tile too narrow for both puts the
  button on a row under the name. A title in capitals is spaced wider, so
  measure it as drawn: "MUDR…" is the name cut, not shortened.
- **An old reading is marked old.** A card that dates its readings ("64.2° ·
  50 min ago") marks one that has not been updated for 30 minutes or more
  as stale (dimmed, with its age in words) so it is never read as a live
  figure; a reading that is current shows no age at all.
- **One outdoor temperature on a card, or each one named by its source
  with its age; a chart of several lines has a legend.** A card that has
  the weather entity's temperature and an outdoor sensor's shows one of them
  (the sensor while it is fresh, the weather's when it is not), or labels
  both by where each comes from and how old it is ("Porch sensor 57° · 35
  min ago", "Weather 51° · 10 min ago"): never two outdoor figures a few
  degrees apart with an age on one and nothing on the other. A chart with
  more than one line names each line in its own colour in a legend beside
  or under the plot, and its axis labels never print over one another at
  390px (fewer ticks, or the labels in a row under the plot).
- **A day's weather is its high and its low, each called that, and how it
  compares with another day is said once, from one function.** "Tomorrow stays
  near 30" of a day that reaches 52 is its low passed off as the day. Say
  "high 52°, low 30°", and keep "drops to 30°" for the night. A card that says
  how tomorrow compares with today works it out in one place, high with high,
  from the rows it draws, and every line that says it (the headline, the
  opened card, a chart's note) prints that one answer:

  ```js
  // rows: a daily forecast's, `{datetime, temperature, templow}`; today and tomorrow by the calendar, never rows[0] and rows[1]
  function tomorrowAgainstToday(rows) {
    const on = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return rows.find((r) => new Date(r.datetime).toDateString() === d.toDateString()); };
    const a = on(0), b = on(1);
    if (!a || !b || typeof a.temperature !== "number" || typeof b.temperature !== "number") return "";
    const by = Math.round(b.temperature) - Math.round(a.temperature);
    return by ? `Tomorrow's high is ${Math.abs(by)}° ${by > 0 ? "warmer" : "cooler"} than today's` : "Tomorrow's high is the same as today's";
  }
  ```

  A second comparison (the lows, or now with this hour tomorrow) stays only
  when the card needs it, and its own words say what it compares ("tomorrow's
  low is 4° warmer than tonight's"): never two figures both called "warmer".
- **A figure a forecast does not give is missing, never zero, dry or clear,
  and a chart's legend names only the lines it draws.** A weather service
  sends only what it has. A forecast row with neither
  `precipitation_probability` nor `precipitation` says nothing about rain
  unless its `condition` does (`rainy`, `pouring`), and one with no
  `cloud_coverage` gives no cloud figure: test for a number, never `v || 0`.
  Read the figure from another weather entity that has it and name that one,
  or leave the line out. "Dry until 6 PM" needs a figure for every hour it
  speaks for, and a line that promises a good sky ("Stars tonight") is not
  drawn while any forecast on the card has rain or cloud in those hours.
  Where a chart of the next day is all that is wanted, Morph's own `weather`
  card already reads it this way: `options.forecast_from` names the weather
  entity (or a list) it turns to for a figure its own service does not give.
  Rain now is never dry: while the weather entity's own state is `rainy`,
  `pouring`, `lightning-rainy`, `snowy-rainy` or `hail` the card says it is
  raining, and nothing on it, headline included, says "dry", "clear" or
  "unlikely" about now. Nor does no forecast: while one is being read, after it
  failed, or where the service has none, the card says which, and draws no dry
  line and no legend for lines it does not have. Ask with
  `this._hass.callWS({type: "call_service", domain: "weather", service:
  "get_forecasts", service_data: {type: "hourly"}, target: {entity_id: id},
  return_response: true})`; the rows are `response[id].forecast`.
- **A door is open only when its contact sensor says so, and unlocked only
  when its lock says so: a lock that is not answering is offline, and "All
  locked" is never said over one.** A door whose contact reads closed is
  never "open", in a row or in a summary. A lock says its own state
  ("Jammed", "Locking"), never "unlocked" because it does not read `locked`;
  one that is `unavailable` or `unknown` is named as offline ("2 locked ·
  Shed lock offline"), and "All locked" needs every lock to read `locked`, as
  "All closed" needs every contact to read closed. A door with a smart lock
  often has two door sensors, the lock's own and a contact sensor on the
  door. `brain.feed.door_pairs` (from `morph/load`) names them, keyed by the
  lock's own sensor: `{lock, contact}`. The door is open only while the
  contact reads open. With the lock locked and the contact closed, the door
  is closed whatever the lock's own sensor says. With the lock unlocked, the
  contact closed and the lock's sensor open, the two sensors disagree: say
  "Unlocked" and, if the card shows the sensors, that they disagree ("lock's
  sensor reads open, door sensor closed"), never "Open". Every line on the card that
  names the door (its headline, a chip, its row) uses one word for the
  pair: "Open", "Unlocked" or "Locked", as Morph's story and brAIn's
  summary do, so the top of the page and the card never disagree.
  A summary or headline a card shows (brAIn's sentence on
  `sensor.brain_house`, a `converse` answer) is held to the same pair: a
  card asking brAIn sends the door's entity ids as `entities`, and Morph
  tells brAIn which sensors disagree; an older sentence is left out once its
  door has closed, locked or stopped answering (*A sentence written earlier*,
  above).
- **A script or scene a Morph tile already runs is not a second control in a
  card.** A Bedtime pill saying "tap to run" in a card above a Bedtime tile
  saying "Ran last night 12:35 AM" reads as two different things. Leave it to
  the tile; a card that must carry it says what it does and when it last ran
  in the tile's words ("Run Bedtime · ran last night 12:35 AM").
- **Every camera is named on its tile, says why when there is no picture,
  and a long grid folds on a phone.** A grid of cameras is the `camera` card,
  or a card that puts each camera's name and state as visible text on its
  tile ("Porch · Offline", "Garage · No picture yet"), never a wall of bare
  pictures that look alike while they load or fail (an `alt` is not a name
  anybody sees). Cameras that all have nothing to show fold to one line that
  names them. On a narrow card (under about 500px) more than four cameras
  start folded behind one header that counts them ("Cameras (6)"), opened in
  place with a tap, so what comes after them is reached without a long scroll.
  A card never fetches pictures more often than the `camera` card does, and a
  folded grid fetches none.
- **A tile with nothing in it is hidden, or says in words what it is for.**
  An empty list or queue ("Sequence · Empty") is not drawn as a dimmed tile
  with a name and "Empty" under it: it is hidden, or in one line says what it
  is for and what is missing ("No zones queued").
- **A setting reads as a setting, and a tile always has its value.** A run
  length or other `input_number` shows its value with its unit and says it is
  a length ("Runs for 60 min · last ran Oct 30"), so it is never read as
  something running now; a tile that cannot read its value says why in words
  rather than showing a name over nothing.
- **No empty space.** The card is as tall as what it draws: no `min-height`,
  padding or spacer kept for a row that is not there, and a part with
  nothing to show is left out, not drawn blank.
- **A level strip sets the level where it is tapped, and the face
  toggles.** A card with a brightness, speed, position or volume strip
  (an `input[type=range]` or a drawn track) sets the level a finger lands
  on with a tap, exactly as a drag ending there would: a tap 30% along
  sets 30%, and the far left (the first 5% of the track) is off. A tap on
  the card's face (its icon, or its icon and name) toggles the thing on or
  off, a drag sets the level as it moves, and the two never share a target:
  a tap on the strip never toggles. Morph's own strips follow the same
  grammar: their whole tile is the face.
- **Folded, a card is about two tile rows tall.** A card that opens (or a
  card with a strip and a face) is at most about 120px folded — two of
  Morph's 56px rows and the gap between them — beside tiles that are one
  row: a face row and a strip row, nothing else. Its other controls,
  readings and history belong in the part that opens, in place. Check it
  at 390px and 1200px; never a 180px card beside 56px tiles.
- **Fields are 16px or larger.** A text box, textarea or select under 16px
  makes a phone zoom the page when it is touched. Morph raises them in a
  card's own shadow root, but write them right.
- **A card stays inside its own width, opened and closed, and every value
  keeps the card's padding at 390px.** Nothing a card draws is wider than the card, and
  nothing it says touches the edge: a figure at the right end of a row stops
  where the card's padding starts, as the name at the left end does, and so
  does the line between two rows. A box with `width: 100%` and padding is
  wider than its place without `box-sizing: border-box`, and so is a grid or
  flex row whose words may not shrink (`minmax(0, 1fr)`, `min-width: 0`). A
  diagram is one SVG that scales with a `viewBox` and its readings are drawn
  inside it (never positioned outside the card's box), and a long row wraps. A sum or summary is built from parts that each stay
  whole ("3h 20m" in a `white-space:nowrap` span) with a separator between
  them, so it wraps at the separator and never in the middle of a figure.
  Morph clips a built card at its edge as a last resort; that hides a
  reading, it does not fix it.
- **A figure still counting is named for the stretch under way and
  compared only with the same point.**
  While a night, a cycle or a day is under way, read from the tracker's or
  the machine's own state (asleep or in bed now), never from the clock or
  from which figures have a value, its figures say "tonight" or "so far"
  ("Asleep 2 h 10 min so far tonight"). A running figure is set against the
  usual one at the same point (two hours into the night) or against nothing
  until it ends, never against a whole one ("3 h less than usual", "usually
  9 h 10 min").
- **A night's total is "last night" only until the next night begins, in the
  closed tile and the opened card alike.** A sleep sensor keeps its last
  total until the tracker writes the next, so its value alone does not say
  which night it is. Take the night from the tracker's own date or wake time,
  else from when the value last changed in its history (never `last_changed`,
  which a restart moves): one that came in on the morning of Nov 19 is the
  night of Nov 18. It is "last night" on the day it came in, while the person
  is up. Once they are asleep again, or on a later day with no new total yet,
  show the time asleep so far or name the earlier night ("Night of Nov 18: 6 h
  40 min"), with no more or less than usual beside it. A total longer than
  the time since they fell asleep is never tonight's. One function picks the
  figure and its words for both faces.
- **A figure that disagrees with its neighbour says why.** Two numbers about
  one thing that cannot both be the whole story (asleep 1h beside in bed 7h,
  a total beside a part that is far smaller) get a one-line note naming the
  likely reason ("the tracker recorded only part of the night"), or a dash
  for the doubtful one. When asleep is under about half of in-bed time, say so.
- **A past time says it is past, in one style: a clock time today, then
  "yesterday", then a date.** "8:12 PM", "yesterday 8:12 PM" at any hour,
  "Nov 18, 8:12 PM" within the week and "Oct 2" before it. Only a time before
  5 AM today is "last night 12:35 AM", from noon on. Never a bare weekday
  ("last on Tue 8:12 PM" reads as the coming Tuesday). Every last-ran, last-on,
  last-seen and since on one card uses the same style. Morph's own cards use
  `pastWhen` (`util.js`); a built card writes the same shapes.
- **A clock time is never split from its AM or PM.** Each time is one piece
  ("8:12 PM" in a `white-space:nowrap` span), so a narrow line wraps before
  the time and "PM" never stands alone on the next one. A stretch of time is
  two such pieces with the dash after the first ("8:12 PM –", "9:40 PM").
- **A list of what happened and what is coming keeps the two apart: the
  next one first, on its own line, and each past one with its date.** A
  pickup, a delivery, a service visit: the next one leads ("Next pickup ·
  Thu Dec 24"), and what already happened sits under it in its own group
  ("Earlier"), each with its date in the style above ("Dec 15, 6:42 AM",
  "last Tue Dec 15"), never a bare "Tue 6:42 AM" among them that reads as
  the coming Tuesday. Past or coming is decided from the event's time
  against now, never from its words or its place in the list.
- **A button names what it does, and a line about what a camera saw is
  said in plain words.** A button's words name the action and what it acts
  on ("Check the driveway camera", "Mark the bins as out"), never a verb
  alone that leaves a person guessing what a press will do; if the press
  takes a while or changes something, a short line beside it says what
  will happen. What a camera or an image check found is said as a person
  would say it ("The camera saw the bins at the curb at 6:40 AM", "No
  picture from the driveway camera since 5:10 AM"), never a field name, a
  model's name, a confidence figure or an entity id.
- **An appliance that is offline is drawn quiet, not as a fault, and says
  since when it was last seen.** Offline is read from Home Assistant, never
  from a name: the entity is `unavailable`, or a `connectivity` binary
  sensor on its device (the entity registry's `device_id`) is off, or its
  own state is a connection value (`offline`, `disconnected`,
  `not_connected`). The tile says "Offline since 6:50 PM" (`pastWhen`, from
  `this._hass.changedAt` of whichever said so), its words and icon in
  `--secondary-text-color`, its edge dashed; never rose or amber, never a
  bare "Not connected" with no time. A tile with no icon starts its text at
  its left padding, never after an empty icon-sized gap.
- **A plug that is on is not a machine that is running: say what the machine
  is doing, never that it is on because its outlet is.** Read it from the
  device's own `running` binary sensor, else from its power sensor (under 5 W
  is standby), both found by the plug's `device_id` in `this._hass.entities`:
  "Running", "Idle", "Standby", "310 W". Only a machine that is running is
  drawn as active or counted ("1 active"), its time is the running sensor's
  (`this._hass.changedAt`) and never the plug's, and a summary never says "All off" while
  an outlet is on. "Off" is said only while the switch is off. Where
  neither sensor is there or answering, and for a high reading on a device with
  several outlets, say only what the plug is ("On").
  `brain.feed.machines` (from `morph/load`) names the switches brAIn knows to
  power a machine; any other switch is on or off. A thing has one name on a
  card, closed and opened.
  Morph's own `switch` and `list` cards already do all of this.
- **A machine that is off shows that it is off, not its empty readings, and
  a chart's line and its fill both end where its readings stop, while a
  reading that only stayed the same is drawn on.** An
  oven, a dryer or a heater in off or standby does not draw its live chart
  (a heat line over nothing) or a dash for each reading it has
  while running (inside, target, time left): one line says so ("Oven is
  off", with when it was last used when that is known), and the chart and
  readings come back when it runs. A chart never carries its last reading
  on to now once the readings stopped (the readout shows a dash, the entity
  is `unavailable` or `unknown`, history has a row with no value): the line
  ends there, the stretch after it is greyed, and a line beside the chart
  says since when ("No reading since 4:02 PM"), never a flat plateau that
  reads as live. A stretch with no readings in the middle breaks the line
  rather than being bridged. Morph's own charts do this
  (`history.stoppedAt`). History rows are changes: hours with no row are the
  same reading still, and only a row that is `unknown` or `unavailable` ends
  one. So never drop those rows before drawing, and never add "now" with the
  last number. Draw one line and one fill per stretch, each fill closed down
  at its own stretch's two ends:

  ```js
  _runs(rows, end = Date.now()) {       // history's {s, lu} -> a list of [time, value] per stretch
    const out = []; let run = null;
    for (const r of rows) {
      const t = r.lu * 1000, v = parseFloat(r.s);         // NaN: no reading
      if (run) run.push([t, run[run.length - 1][1]]);     // the last one held until here
      if (!Number.isFinite(v)) { run = null; continue; }
      if (!run) out.push(run = []);
      run.push([t, v]);
    }
    if (run) run.push([end, run[run.length - 1][1]]);     // still the reading now
    return out;
  }
  ```

  A figure worked out from the readings (time spent standing, time over a
  limit) counts only those stretches, and is a dash when there were none: "0m"
  says it was measured.
- **A total agrees with the figures beside it, and a level stops at full.**
  A "Last 24 hours" total, its chart and the card's "today" and "yesterday"
  read the same meter from the same source (statistics' `change`, summed, or
  the rise of its readings; never a `state` field, which compressed history
  does not send): a block whose series came back empty or failed says so in
  words ("No readings for the last 24 hours") or is left out, never "0 gal"
  over a blank chart beside "223 gal today". A fill level (a tank, a bin, a
  reservoir) above 100% is shown as 100% and "over full", never a bare
  "107%".
- **No line a card writes ends in an ellipsis: a tab, a chip, a subtitle, a
  header's status line, a row's name and status, a small tile's name and
  status summary and an opened card's own sentences fit whole or wrap, the
  time or amount in one is never the part cut, and a span of an hour or
  more reads in hours and minutes.** A small tile (an appliance, a thermostat) at
  390px says its summary in two lines or in fewer words ("2 alerts", not
  "2 alerts: filter due and the…").
  "Done 9:05 PM", "Running · 31 min left", "1 h 25 min left" (never "85
  min left" or "5100 s": a `duration` sensor in `s`, `min` or `h` is said
  in hours and minutes from an hour up, as Morph's own tiles do), never a sentence cut off ("last
  load ended 6:15 …", "last notice Nov 2…"). Check it at 390px, closed and
  opened. An appliance's status keeps its figure ("Cleaned 2h ago",
  "Washer · 31 min left"): shorten the words before it, or let it wrap,
  never "cleaned …". A line about the past shortens its date to a word ("Yesterday
  8:12 PM") before it gives up words; a sentence wraps (`white-space:normal`,
  no `text-overflow:ellipsis`). A status line that names several things
  names the ones that are on or running first, then the rest, so the part
  that wraps is the part that matters least. A name from a calendar or
  another integration is shown whole, as written, with its time on its own
  (a next event is its title, then "Sun 9:00 AM" beside or under it, never
  "Title · Sun 9:00 AM · Next…" in one cut line). What still does not fit
  belongs in the opened part, not after an ellipsis.
- **A flag and the words about it come from one source.** When the house
  keeps a helper for a state ("load waiting" as an `input_boolean`), the
  card's toggle and its sentence both read that helper: never a sentence
  worked out from the cycle's end ("the load can come out") beside the helper
  saying Off. The helper is the household's record: the sentence says only
  what the helper says, so with the helper Off the card makes no claim that
  something is waiting.
- **A diagram's labels are 12px or larger as drawn and clear of its lines,
  a state it shows (off, heating) is said at the card's text size, its
  figures are as strong when the system is idle as when it runs, and the
  labels that act are 40px targets.** An SVG scaled down by its `viewBox` shrinks its text: work
  the font size out at the width it is drawn at 390px (an 8-unit label in a
  600-unit viewBox drawn 340px wide is 4.5px), or draw the labels as HTML
  beside the diagram. A word that says what the system is doing ("off",
  "heating", "fan only") is the card's own text (14px), in HTML beside or
  over the drawing, never a small label inside it. A label that opens or
  sets something carries a 40px hit area. No label sits on a duct, a coil,
  a pipe or a leader line at 390px: a drawing too narrow for its labels
  keeps the shape alone and puts the readings in a row under it (HTML, the
  card's text size), each named by the part it reads. Only the shape goes
  quiet at rest: a figure faded with it (`opacity` on the group) cannot be
  read. A drawing that fits at 1200px stays as it is there.
- **A judgement names what it was judged against.** "Low", "high",
  "unusual" or "check the filter" says the usual value beside it ("a 9°
  drop, low: usually about 15°"), taken from a baseline the house has (a
  statistic, its history, a sensor brAIn keeps), never a constant written
  into the card. With no baseline to name, say the figure without the
  judgement.
- **Everything you can press is a 40px target and 44px on a phone: a
  tile's or row's Lock or Unlock button, a footer's buttons, Tune and
  refresh, a person's tile, header icons and every chip included, its word
  never clipped or traded for a bare icon, no two targets overlap, and a
  chip that cannot be pressed does not look like one, measured by the
  element's own box.** A word with a click handler ("Tune" in a header)
  is a target too, and a `::before` around a 30px button does not make it
  44px. A
  tile's or row's action
  button (Lock, Unlock, Open, Start) is the press that matters most on the
  card: give the one class they all share `min-height: 40px`, padding and
  `line-height: normal` (a fixed `height` or a tight `line-height` cuts the
  bottom of the word), never a size per card, and never a fixed `width` or
  `overflow: hidden` on it: the button is as wide as its word plus its
  padding. On a phone (`@media (pointer: coarse), (max-width: 639.98px)`)
  a button is 44px tall: the Lock and Unlock buttons, the buttons along a
  card's foot (Ask brAIn, Tell brAIn, Refresh), a header's Tune, and a
  person's tile or row that opens the person, and every chip (a
  temperature chip, a room chip, a name chip) is 44px too, or has a 44px
  box drawn around a smaller pill. A scene chip, a mode button, a small text button, the icon
  buttons in a card's header (refresh, a settings or tune icon), a calendar's
  or a person's name chip, a temperature chip, a row that opens a person, a
  reading chip that does something when tapped (a `div` with a click handler
  is a target too) is at least 40px tall and 40px wide (`min-height` and
  `min-width`, never a fixed `height` under it), at 390px and at 1200px, with
  a gap between neighbours, so a finger on a phone hits the one it means. A
  row of chips wraps rather than shrinking them, and its rows keep a gap: a
  chip in a row that can wrap has its whole 40px box in the flow, never a
  negative margin, which lays one row's boxes over the next. Where a 40px
  box would move the layout (a word inside a sentence, a slim chip alone on
  its line), keep the look and pad the box itself: `padding-block` with an
  equal negative `margin-block`, so the element's own box (what a tap and a
  measure hit) is 40px. A tile's name and its Lock or Unlock button both
  stay whole on a narrow tile: the name wraps, and the button keeps its word
  (on a row under the name when the tile is too narrow for both). A transparent
  `::before` does not count inside a row that scrolls sideways or any box
  with `overflow` other than visible: it is clipped there, and the box a
  finger can hit stays small.
  Morph does not resize a built card's buttons for it (a blanket rule pushed a
  twelve-column hour grid out of its card), so a grid of buttons that does not
  fit at 40px has fewer columns, wraps, or scrolls sideways inside its own box:
  never smaller buttons, never buttons pushed past the card's edge.
  A header's icon or word button (refresh, Tune) reaches 44px on a phone by padding
  its own box, never by drawing the icon bigger. A reading that only shows
  a value (a temperature in a row of figures) is plain text with no pill,
  border or fill, so nothing invites a tap it would not answer; give it a
  pill only when it does something, and then it is 40px.
- **Text is 4.5:1 against what it sits on, in light and dark themes, a
  button's own word included, and a card with a background of its own gives
  its words and buttons their colours from that background.** A drawn sky, a
  photo or a deep fill stays dark on a light page, where `--text` is dark too.
  Set Morph's text variables once, on the element that has the background, by
  how light it is now, so everything in it follows, and give each button
  `color:inherit` (a browser's own button text follows the page):

  ```js
  // `dark`: whether the background is dark behind the words, not the page's theme
  const ink = dark ? ["#FFFFFF", "#E3E8EE"] : ["#101316", "#2B3138"];
  for (const v of ["--text", "--primary-text-color"]) sky.style.setProperty(v, ink[0]);
  for (const v of ["--muted", "--quiet", "--secondary-text-color"]) sky.style.setProperty(v, ink[1]);
  sky.style.color = "var(--text)";   // and in the card's style: button { color: inherit }
  ```

  Judge `dark` where the words are, at each colour the background takes through
  the day. A middle tone where neither ink reaches 4.5:1 gets a plain dark layer
  behind the words. A word button (Tune) and the icon beside it (refresh) are
  one colour. A filled button ("Start" on an amber or
  peach fill) uses a text colour picked against that fill, checked in each
  theme, never the page's text colour by default. Take
  colours from the theme's variables (`--primary-text-color`,
  `--secondary-text-color`), never a fixed colour picked on one theme: an
  accent chosen on a dark page is unreadable on a light one. A small label
  ("History", an hour tick, "1 change") is text too: it uses the same
  variable, never a grey mixed toward the background or dimmed with `opacity`.
- **Every button shows an icon or words, and has a name.** Icons are inline
  SVG you draw yourself: an `<ha-icon icon="mdi:…">` or any icon font is
  blank when its set is not loaded in the card, which leaves a round button
  with nothing on it. An icon-only button carries an `aria-label`. A button
  that cannot be pressed right now is dimmed or not drawn, never left
  looking like the others.
- **A picture of light and dark keeps its colours in every theme: the lit part
  of a moon is the pale part.** `--text` is dark on a light page, so a moon
  drawn lit in `--text` and dark in `--surface` turns inside out there. Here
  alone fixed colours are right (a pale disc, a dark shadow, a thin `--line`
  edge so both show on either page), and the lit share and its side match the
  words beside it in both.
- **A person without a photo gets a round badge with their initial, never
  an empty or striped placeholder.** Use the person entity's
  `entity_picture` when it has one; otherwise draw the first letter of the
  friendly name on the theme's accent colour. A tile's tappable header is
  part of the 40px rule above: a 32px header row is too small however wide
  it is.
- **Struck-through text says a chart line is hidden or a to-do is done,
  never that an option is not chosen or cannot be used now: that one is
  dimmed, with one short line that says why and what to do.** In a row of choices (a chart's Day,
  Week and Month) the chosen one has the fill and the rest are plain text at
  full contrast: a line through "Month" reads as a choice that is gone.
  A cleaning mode or a room a vacuum will not take now is disabled, and one
  line by the row gives the reason the machine gives and the way out ("Mop
  modes need water: fill the clean tank"). A chip is dimmed only where the
  card knows it cannot be used, and the line then says why in the words the
  card knows.
- **No words are drawn over other words.** A title and the summary beside
  it, a label and its value, a badge and a name each have their own room in
  the normal flow: never `position:absolute` over another line, never a
  fixed height that a wrapped line spills out of. A header summary that does
  not fit beside its title goes on a line of its own under it, composed
  short ("2 screens on · 1 playing", never a list of every name).
  Morph measures this at 390px.
- **A picture that does not load is not drawn.** A map, a snapshot or a
  cover whose `img` fails (its `error` event) is hidden, or replaced by one
  line that says why ("No map yet"), never a broken-image icon with its alt
  text beside it.
- **A machine's card says what Coming up says, its closed tile and its
  opened card both lead with what the machine is doing, the room it is in
  and a warning come after that state and never in its place, and each
  figure says which run it is from.** A
  vacuum, a washer or a printer reads its state from the
  same entity (and attribute) as its lane in `coming_up_lanes`, so while
  Coming up says "cleaning · 43 min so far" the tile and the opened card say
  Cleaning, never Docked or Idle. The room it is in comes after the state
  ("Cleaning · Kitchen"), never in its place: a room name alone does not say
  the machine is running. The same holds for every state that is not at
  rest, read from the entity's own state and never from which line has a
  value: "Paused · Kitchen", "Returning to dock", "Error · stuck brush"
  (the error in the warning colour). Only a machine at rest says its last
  run in place of a state ("Docked · cleaned Nov 28"). A warning the device raises (water tank low, bin
  full, a stuck brush) is a second part after the state ("Cleaning · water
  low"), in the warning colour, or a line under it where the tile has two:
  "Water low" alone over a vacuum that is cleaning hides that it is
  running. Opened, the card's first line is the same state and warning,
  above its controls and figures. A vacuum that goes back to its dock mid-run (to
  wash its mop or empty its bin) is still on the same run, timed from when
  that run began. A figure the device reports only at the
  end of a run (area cleaned, time running) is labelled as the last run's
  while a new one is under way ("Last run: 12 m² · 45 min"), never "0 m²
  cleaned · 45m ago" beside a run that is going. A reset of a counter (a
  filter, a brush, a mop) is a quiet, secondary control that asks a second
  tap ("Reset the brush?"), never the same weight as Locate or Start, and
  its label is whole at 390px.
- **A sensor's resting word never stands alone under a machine's name, and a
  finished job has its next step only until somebody has done it.** "Clear", "OK" or "Off" is the answer
  to one question (is there a fault?), and beside a printer "Clear" reads as an
  empty plate. Say what the machine is doing from its own state, and name the
  question if the answer is shown ("No print problem"). A BRUH Bambu Studio
  printer whose Status is `finish` says "Finished · take the print off" while
  its Plate clear sensor (`translation_key` `plate_clear`) is off, "Finished"
  while that sensor is unknown or unavailable, and calls the plate clear only
  while it is on, closed and opened alike. Morph's own `entity` card on any of
  the printer's Status, Print problem or Plate clear already does this. A
  machine's state says "finished" until its next run, so a summary or a brief
  names a job as something to do only while what records it (the plate sensor,
  the helper for a waiting load) says it is still waiting.
- **A broken card is this house's to fix**, by a Tell or in a chat, not a bug
  in Morph: Morph files the repair as one of brAIn's cases in Needs you rather
  than sending it to Morph's developers.

## The design rules (these are the acceptance criteria)

1. **Nothing floats over anything.** No popups, sheets or overlays. Things open
   in place, and the rest of the page moves around them.
2. **One grammar.** Tap does the main thing. Slide sets a level. Hold opens the
   card in place, with its options and its history. In Edit, tap edits and hold
   talks to brAIn. The short pull left that opens the room rail on a
   touch screen's right edge is an opening gesture, not a slide (it sets no
   level): keep it, and never make the rail answer a plain touch or a vertical
   swipe, which is the page scrolling.
3. **No chrome.** No Done buttons, tabs, chevrons, instruction rows or drag
   handles in normal use.
4. **One control, one place.** Never repeat a control in a second card.
5. **Scenes sit above lights**, as words, in every room; as chips, rows or
   groups only where the household asked (`options`, the card table above).
6. **Quiet by default.** A group gets a label only when it needs one. Fans and
   blinds sit after a room's lights in a group labelled **Comfort**.
7. **Tiles don't waste space.** Things of one kind go together, and a row only
   holds things of the same height.
8. **Opened things stay where they are.** An opened card keeps its row and
   column, grows right (or left, at the end of a row) and down, and its
   neighbours step to the nearest free place.
9. **Make room first, then grow.** Neighbours move before the card expands;
   sections never jump sideways and never overlap.
10. **Tap outside folds it back**, all the way to the compact face.
11. **History belongs to its device**, in the device's colour, starting with
    its icon and name.

12. **One list of brAIn's cases.** It lives in brAIn's own Needs you; never a
    hand-built card or page that lifts doors and locks, lists findings again,
    counts them or carries Yes/No/Snooze. Never hand-set what is normal (a
    "96 h" threshold): brAIn measures it.
13. **No empty-state text and no tooltips.** A section with nothing in it is
    not drawn; nothing says "All quiet", and no control carries a `title=`
    hover text (nothing floats).
    The one exception is a hosted Lovelace card that has nothing to draw: it
    says so in one quiet line rather than vanishing from the page (a
    conditional card whose condition is false) or standing there as an empty
    box, once it has had the time to load.

When a request conflicts with a rule, do what was asked and say which rule it
bends.

## Making a change well

- **Look first.** A request from the editor comes with a picture of what was
  held, taken the moment it was held: "this" means what is on the screen, and
  the YAML only says what is configured.
- Make the smallest change that does what was asked. Moving a card is moving
  one item between lists, not rewriting the file.
- Put a new section on the floor where it belongs, near related sections.
- **Do the whole thing.** You are brAIn, the same one as the chat, with the
  same reach. When what was asked needs Home Assistant to change too (a
  template sensor the card reads, an automation the button runs, a helper, a
  script, a renamed entity), make those changes as well, check them, and list
  each one in `home_assistant` so Undo can hand it back. Never stop at the
  dashboard half and leave the rest for somebody to do by hand. Leave alone
  anything in the house the request does not need.
- `protected_entities` still applies to acting on an entity. Showing one on
  the dashboard is fine.
- What you learn about the house (what a device is, where it is, which sensor
  measures what) is brAIn's memory, not `LEARNED.md`. In a chat, remember it
  as you always do; a Tell carries it in its answer.

## Checking your change

- **The YAML parses.** A file that does not read is not applied: Morph keeps
  showing the last version that did and says why.
- **Every entity exists.** Check ids against the house with your tools; a card
  for an entity that does not exist draws as "unavailable".
- **Morph reads it back.** After a Tell, Morph compares the file with how it
  was and tells the person what is different on screen. A change that is not
  in the file is shown not to have happened.
- **Code loads.** A copy in `frontend/` or a card in `cards/` that throws is
  reported; read it once more before you answer.
- **A card holds up on a phone.** At phone width Morph measures each card in
  `cards/` as it is drawn: text cut by an ellipsis, a line clamp or a hidden
  overflow, anything to press under 44px, a diagram label under 12px or on
  one of its lines, an entity id Home Assistant does not have. What a card
  breaks comes back as a suggestion to fix that file, naming each one. After a
  Tell, Morph measures every card the change touched, before it says the change
  is made: what is cut, too small or drawn over something comes back to you
  once, in the same request, and what is still wrong after that is told to the
  person.

## When to ask instead of act

Act on what was asked. Ask only when what is left is a choice that is the
person's, never yours to guess:

- **A merge with more than one reasonable answer** (an update rewrote the code
  a change was in): ask, one option per way, plus one that uses Morph's own.
- **Something only the household knows**: which of two rooms a device is in,
  whether a card nobody uses should go.

Never ask for confirmation of what was asked, and never ask about a detail you
can read off the house.

A number a card works out from other sensors (a difference, a sum, a rate, a
cost) is not a question: Home Assistant records entities, so make a template
sensor that holds it, show that sensor on the card, and say so. A value
calculated only in the card has no history and nothing an automation can use.

# Home Assistant dashboards (brAIn 5.0)

Morph is now also a layer on **Home Assistant's own dashboards**. A
dashboard the household has let brAIn change ("Let brAIn change it" on the
brAIn button, bottom right of any dashboard) stays an ordinary Home
Assistant dashboard, drawn by Home Assistant: every built-in card, every
HACS card, the visual editor, the sidebar and themes work exactly as they
do anywhere else. What Morph adds is that you can change it, and that every
change is kept.

## The files

| File | What it is | Who writes it |
|---|---|---|
| `dashboards/<key>.yaml` | One Home Assistant dashboard (`default` is the default one, otherwise its url path): its Raw configuration editor YAML, `views:` at the top | You, Home Assistant's own editor (Morph copies it here), a person |
| `archive/<key>.yaml` | A dashboard that was deleted in Home Assistant, as it last was; nothing reads it | Morph |
| `types/<slug>.yaml` and `types/<slug>.js` | Card types: a card built once and used anywhere | You |
| `themes/*.yaml` | Home Assistant themes, loaded into Home Assistant | You, a person, and a Morph update where a value is still Morph's own |

- **Edit `dashboards/<key>.yaml`, never Home Assistant's `.storage`.** The
  moment you write the file Morph saves it to Home Assistant and every open
  screen redraws. Do not use `update_dashboard` for a dashboard kept here.
- A change made in Home Assistant's own editor is written back into the
  file and committed as *Edited in Home Assistant*.
- A file that does not read as YAML is not sent: Home Assistant keeps the
  last version that did until the file is fixed.
- Keep every card you were not asked about exactly as it is.
- **A dashboard with `morph: {mirror: {tabs, rail}}` at its top is a mirror
  of `dashboard.yaml`** (made by "Bring over your Morph dashboard"): Morph
  writes it again from `dashboard.yaml` whenever that file changes, a tab
  per floor (`tabs: floor`) or per room (`tabs: section`), with the room
  rail on or off (`rail`). So a lasting change to a mirror is made in
  `dashboard.yaml`, never in its `dashboards/<key>.yaml`, and a change to
  how it is laid out is a change to the mark. Removing the mark makes it an
  ordinary dashboard that stays as it is.

## What to use for a card

1. **A card Home Assistant already has** (tile, thermostat, entities,
   heading, grid, conditional…), or **a HACS card this house has**
   installed (check `lovelace_resources` first; never install one without
   asking).
2. **Morph's own cards**, which are Home Assistant cards too, each with
   Home Assistant's visual editor: `custom:morph-<kind>-card` where kind is
   one of `light`, `light-group`, `fan`, `fan-group`, `cover`,
   `cover-group`, `lock`, `switch`, `button`, `vacuum`, `climate`,
   `sensor`, `readings`, `meter`, `media`, `camera`, `list`, `person`,
   `weather`, `alarm`, `scenes`, `entity`, `note`. They take `entity` (or `entities` for `readings`, `list`,
   `scenes`), `name`, `icon` (an `mdi:` icon in place of Morph's moving
   one), `room` (names starting with it are shortened), `color` (amber
   sand sky violet teal lime rose peach indigo), `tap_action`,
   `hold_action` and `double_tap_action` (Home Assistant's own actions:
   left out, tap does the main thing and hold opens the card in place),
   `detail` (any Lovelace card config, shown under the card while it is
   open), a thermostat takes `actions` (up to four scripts, scenes or
   buttons), and `scenes` takes `options` with `names`, `variant` and
   `groups` (the table above). Every one of these is in the card's visual editor.
   A house's own kind (a copy of `cards.js` that adds one) is
   `custom:morph-<its kind>-card` too.
   `custom:morph-cases-card` (brAIn's cases; `area:` or `entities:` for one
   room's) and `custom:morph-ask-card` are Morph's too.
3. **A card type** (below), when the card will be wanted again or in more
   than one place.

A **HACS card** is changed through its own config and, for looks, a
`card_mod:` block when card-mod is installed (ask before installing it).
Never edit a HACS card's JavaScript: HACS overwrites it on update. When the
change needs its code, make a card type that wraps it (`kind: template`) or
copies it (`kind: element`), and say so.

## Size and layout

A dashboard tab is Home Assistant's **sections** view: sections of a
12-column grid whose rows are 56px (with 8px gaps), laid out by Home
Assistant. A card's size is its `grid_options`:
`{columns: 1-12, rows: <number> | "auto"}` (half a section is 6, the
whole of it 12; `"auto"` is as tall as the card's own content). Every
Morph card has a size of its own (a strip one row and six columns, a
reading two rows, a thermostat the whole width and as tall as its
controls, a camera or forecast three) and FILLS whatever it is given: change `grid_options`
to make one bigger or smaller, never a style. A section is
`{type: grid, cards: [...]}` with an optional `column_span` (how many of
the view's columns it takes); the view's `max_columns` caps the columns.

Morph's switch is on the view, under `morph:` (off unless set): `rail`
(the room rail down the right edge of a touch screen). Nothing on a view
reorders itself or folds. A section's name is its first `heading` card.
In edit mode the rail is off.

To SEE a dashboard as Home Assistant draws it, use `screenshot_panel`
with addon `Home Assistant` and screen `<url_path>/<view path>` (no
screen lists every tab): look before you answer about how one looks, and
again after you change it.

## Card types (`types/`)

A card type is built once and used anywhere as `custom:morph-type-<slug>`;
it appears in Home Assistant's card picker as "Morph · <name>" with a
visual editor for its variables. A copy holds only its variables, so
**changing the type changes every copy on every dashboard at once**. Its
`.js` is card code like any other: the rules under *Custom card code* hold,
that nothing private is in it included.

```yaml
# types/thermo-buttons.yaml
name: Thermostat with buttons
description: A thermostat with the scripts that go with it.
kind: template
variables:                       # what a copy sets; the editor draws these
  - name: entity
    label: Thermostat
    required: true
    selector: {entity: {filter: [{domain: climate}]}}
  - name: boost
    label: Boost script
    selector: {entity: {filter: [{domain: script}]}}
  - name: title
    default: Climate
card:                            # any Lovelace card config; [[name]] is a variable
  type: vertical-stack
  title: "[[title]]"
  cards:
    - type: thermostat
      entity: "[[entity]]"
    - type: button
      entity: "[[boost]]"
```

A copy: `{type: custom:morph-type-thermo-buttons, entity: climate.downstairs, boost: script.boost}`.
`"[[name]]"` alone is the value itself (a list stays a list); inside longer
text it is the value as text; a variable nobody set leaves its key out.

For a card nothing existing can draw, `kind: element` and
`types/<slug>.js`, whose **default export** is the card's class (the
contract in "Custom card code" below: `setConfig` gets the copy's
variables, `hass` is set on every change). A new version of the code is
picked up by every open page without a reload.

When a Tell is about a copy, the request says whether the person wants
**just this one** (change its variables in the dashboard, or make it a
plain card) or **every copy** (change the type). When it does not say,
change only that copy and say the type could be changed instead.

## Themes (`themes/`)

Ordinary Home Assistant theme files (`Name: {variable: value, modes: {light:
…, dark: …}}`), loaded into Home Assistant beside its own themes and
repainted live. `Morph` (light and dark), `Morph Medium`, `Morph Light` and
`Morph Dark` are here. An update of Morph brings its newer values to these
four, and leaves every value this house changed as it is. A
view's look is its `theme:` key; the house's is `frontend.set_theme`. Every
Morph card reads Home Assistant's variables (`primary-background-color`,
`card-background-color`, `primary-text-color`, `secondary-text-color`,
`divider-color`, `primary-color`, `ha-card-border-radius`) and Morph's
palette as `morph-amber`, `morph-sand`, `morph-sky`, `morph-violet`,
`morph-teal`, `morph-lime`, `morph-rose`, `morph-peach`, `morph-indigo`.

## Morph's older view

`type: custom:morph-view` was Morph's own view type, and a 5.0 conversion
wrote it. Morph changed every such tab to Home Assistant's `sections` once
(5.1), keeping its `morph:` switches, because Home Assistant's own sections
view edits, sizes and arranges cards and Morph's view did not. Do not
write `custom:morph-view` for a new tab: use `type: sections` with the
`morph:` switches above.

# Answering a Tell (reference)

A Tell is a task: the prompt says what was held and asked, and the answer is a
JSON object whose schema travels with the task. The schema's own descriptions
say when each field is filled; in short:

| Field | What it is |
|---|---|
| `summary` | What you did, for the person |
| `files` | Each file under /config/morph you changed |
| `home_assistant` | Each change made in Home Assistant itself; Undo hands it back to you |
| `saw` | With a picture only: what in it the request is about |
| `needs_person` | What is left for a person to do by hand |
| `question` | A choice that is the person's, as two or three buttons |
| `lesson` | A lasting rule about this household's dashboard |
| `lesson_about` | The card, section or card type the lesson is about; left out for the whole page |
| `lesson_replaces` | Each household rule the request ends, copied whole; `lesson` takes its place |
| `facts` | What you learned about the house, for brAIn's memory |
| `code_issue` | What you changed in Morph's own code, for Morph's developers |

Morph asks the person whether to send a `code_issue`; never file one yourself.

## Answering a variants request

A Tell about one card asks for **variants** unless the person pressed *Just do
it*. The prompt says so (“variants of one card”), and the run can only read: no
file, no Home Assistant change. The person sees each variant drawn live in the
card's place, with the house's real states, flips between them, keeps talking to
any one of them, and Morph KEEPS every variant of the card (A, B, C…); promoting
one is one commit (and asks you for the Home Assistant changes it needs, only for
the one promoted). Every round on a card continues the same thread with you, and
the prompt lists the earlier rounds and the variants the person has: do not
repeat one.

- **Genuinely different ideas, not three shades of one.** A different card type,
  a different layout or a different thing put first (one big number; a chart of
  the rooms; the switch with its timer). Two versions that differ only in a
  name or an icon are one version.
- **Keep the card's entities** unless the request asks otherwise, and check any
  entity you add exists.
- **Each version is the card's whole config**, the keys dashboard.yaml takes for
  one card, without `id` (Morph keeps the card's own). A version that does not
  read as a card is dropped before anybody sees it.
- **A variant may be code.** When no existing card can draw the idea, or the card
  is a copy of a card type and the idea is in its code, give `type_code`: the
  whole card type as `types/<slug>.yaml` would hold it (kind `element` with the
  whole `js`, whose default export is the card's class; or kind `template` with
  its `card`), and make `card` a copy of it (`type: custom:morph-type-<slug>` and
  its variables). Reuse the card's own type slug to change that type (promoting
  it changes every copy); a new slug for a new type. Morph draws the code from
  your answer and writes the files only when the person promotes the variant.
- **`label` is at most two words** (“Compact”), and **`idea` one line** (“One
  line, temperature first”).
- **`needs`** lists what a version needs from Home Assistant that does not exist
  yet (a template sensor for an average), one line each; nothing is made unless
  that version is picked.
- A request names the variant it starts from (“START FROM VARIANT B”, “MAKE
  VARIATIONS ON VARIANT B”). When the person pointed at a part of it, the prompt
  has **THE MARKED PART**: what it is (a row, the chart, a control, the title),
  the entity it belongs to and where that sits in the version's YAML, and what
  is wrong with it. Answer with two or three different fixes to THAT part and
  keep the rest of the version as it is.
- When what was asked is not about this card (the page, its header or layout, a
  theme, another card or room, Morph's own code), give no variants and say in
  `elsewhere` what it is about. You are then handed the same words as a change to
  make at once, so when a variant of this card could be the answer, give variants.
