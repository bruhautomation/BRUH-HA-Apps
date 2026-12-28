# BRUH Twinkly

BRUH Twinkly specifics: the Twinkly local API as this add-on uses it, how a look becomes a movie in the lights' memory, the managed memory, the live preview, finding the lights, the integration, brAIn's tools, and what has not been tried on real lights.

Part of the project notes (see `CLAUDE.md` › *Where the notes are*). Read this file before changing what it covers; add a rule here, in two or three sentences, not in `CLAUDE.md`. A rule that ends in […] has more behind it: search for its first words in `docs/notes/detail/twinkly.md` before changing what it holds. What each rule cost to learn (the issues, the first versions that got it wrong) is in `docs/notes/history/twinkly.md`.

## Why, and the Twinkly API

- **Why it exists.** Twinkly's app has hundreds of effects, nearly all fast and bright, and few have a speed control. A Twinkly plays *movies* from its own memory, and the local API lets anyone write one. So BRUH Twinkly draws calm looks itself (`panel/effects.py`) and writes them as movies: they keep playing with Home Assistant off, and every speed is slow by default (`period_seconds(speed) = 24·0.68^(speed-1)`, 24 s per cycle at the slowest).
- **The API is the community-documented `/xled/v1` one** (`panel/twinkly.py`; read from the `xled` and `ttls` packages' source, because xled-docs.readthedocs.io is not reachable from a cloud session). `gestalt` needs no login. A login is a challenge (`login`) and `verify` with the token in `X-Auth-Token`. […]
- **Two kinds of memory.** Firmware from about 2.5.6 keeps up to ~15 movies (`GET movies` with `available_frames` and `max_capacity`; `movies/new` then `movies/full`; `movies/current` chooses one; `DELETE movies` deletes **all**, never one). Older firmware keeps one (`led/movie/full` then `led/movie/config`), and `movies()` answers `None` for it: every play replaces it and nothing is managed. […]
- **A look's movie is named by its settings.** `unique_id` is a uuid5 of the look's settings, the bulb count and the profile (`movie_uid`), so the add-on recognises its own movies in memory — the tree's list says which look each is — and plays a stored look without writing it again. Change any setting and it is a new movie. […]

## Drawing a look

- **A look is drawn as a seamless loop in display space, then put into drive space.** Every bulb's cycle runs a whole number of times per loop and events sit on a circle of time, so the last frame flows into the first. […]
- **A tree's shape comes from its layout**, `led/layout/full` (2D or 3D coordinates from the app's camera mapping). The trunk axis is the one along which radius shrinks with height. A layout the device synthesized, or none, falls back to a cone (`_cone`). The editor's preview draws the same shape.
- **A described look is layers, not code** (`panel/compose.py`, style `composed`). It is how an effect a person describes in words becomes frames: brAIn writes the layers, the add-on checks and draws them. […]
  - **The schema.** A look: `layers` (1–6, bottom first), `loop` (seconds, 4–60, default 20), and the usual `name`, `brightness` (5–100), `seed`. Every colour layer takes `colors` (1–8 hex, required), `blend` (`normal` default, `add`, `screen`, `multiply`, `lighten`), `opacity` (0–100) and `region` (`{"axis", "from", "to"}` in % along an axis; `from` > `to` wraps round). […]
  - `solid`. `gradient`: `axis`, `turns` (−8–8, spiral), `repeat` (1–12), `sharpness` (0 melts, 100 stripes), `cycles` (−30–30; 0 still, and a still gradient on height/radius/index runs first colour to last instead of round). […]
  - Examples: *candy-cane spiral* `[{"type":"gradient","axis":"spiral","turns":3,"repeat":2,"sharpness":85,"colors":["#E5262B","#FFE4CE"],"cycles":1}]`; *fireflies over deep blue* `[{"type":"solid","colors":["#0B1E4D"]},{"type":"sparkle","colors":["#D8F25C","#FFD27A"],"density":25,"fade":30,"blend":"add"}]` with `loop` 30; *slow aurora rolling up* `[{"type":"solid","colors":["#04122A"]},{"type":"noise","colors":["#04122A","#0E6E6A","#16C79A","#7B2FF7"],"axis":"height","cycles":1,"flow":1,"contrast":60,"coverage":70}]`.
  - **Where it goes in.** Everywhere a look does: the page's `/api/render`, `/api/trees/{tree}/live` and `/api/looks`, and `/api/ha/action`'s `save_look` (`layers`, `loop`; `based_on` a described look keeps its layers). […]

## Writing, previewing and the memory

- **Managed memory is a switch a person turns on, once.** A look that does not fit raises `NeedsRoom`, and the page asks before anything is cleared (the HA services answer 409 with the sentence). […]
- **Tapping a look tries it; only a press writes.** A tap on the Looks tab streams the look over the live preview (`tryLook`, the look's id sent to `/live`), so tapping through looks never fills the memory, and the bar it opens says what the tree goes back to. […]
- **The live preview is real-time mode over UDP 7777** (`Live` in `panel/trees.py`). Packet v1 (`0x01`, token, LED count, data), v2 (`0x02`, token, `0x00`, data) and v3 for firmware 2.4.14+ (`0x03`, token, `00 00`, fragment index, up to 900 bytes). […]
- **A play must forget the cached status on every path.** The panel caches a tree's status for 3 s (`STATUS_TTL_S`), so a play that does not call `forget_status` leaves the integration's immediate refresh reading the old look. Any new path that changes what a tree plays forgets it. […]

## Finding the lights and who the page answers

- **Finding the lights needs no host network.** Twinkly's discovery is a UDP broadcast to 5555, which a bridged container cannot send onto the LAN. Instead `discovery.py` reads the Supervisor's `/network/info` (readable at the default role), takes the private IPv4 networks (a prefix wider than /24 becomes the /24 around Home Assistant) and asks every address for `/xled/v1/gestalt`, 64 at a time. […]
- **The page answers the ingress proxy and loopback, and a GET or HEAD from the hassio network** (`server.guard`, `HASSIO_NETWORK`): brAIn photographs every BRUH panel from there (`brain/panel/devloop/screen_targets.py`). Every write is still the proxy's or loopback's, because a write can clear a tree's memory. […]

## The integration and brAIn

- **The integration is the BRUH Garden pattern** (`custom_components/bruh_twinkly/`): discovery from run.sh with the add-on's hostname, the bearer token in `/config/.bruh_twinkly/api_token`, a summary polled every 30 s, and `/api/ha/action` for every service, each raising `HomeAssistantError` with the add-on's sentence. […]
- **A first install is announced only once Home Assistant can find the integration** (`run.sh`, `announce_when_findable`). The reason, and why it is made while Home Assistant is down, is in `docs/notes/boxes.md`; the block is the same word for word in every BRUH run.sh.
- **What was asked of the lights is in the log, one line each.** A play, a clear or a write from the page is a job, which answers 200 whatever happens, so `App.job` logs how it ended; a refused request carries its reason on its own access line (`_error` sets `why`). A refusal by the lights ends with what they answered (`TwinklyError.reply`, stripped of line breaks), set only in `Twinkly.request`: the sign-in's answer holds the token.
- **brAIn's three tools** (`ha_mcp_server.twinkly_status` / `twinkly_control` / `twinkly_design`), listed only where the `bruh_twinkly` domain is (`ADDON_TOOL_DOMAINS`). `twinkly_status` is on `ANALYST_TOOLS`; the other two are on `ANALYST_DENIED`, both `GATED_MCP` copies and `CONTRACT_REFUSED_TOOLS`. […]

## The page

- **A set of lights is shown by the name the household gave it** (`Tree.name`): its light's or device's name in Home Assistant, else a Rename here, else the Twinkly app's device name. […]
- **A colour dot close to its chip's background gets an edge** (`colorDot`: contrast with `--panel` under 1.5 adds `.edge`, a 1 px `--muted` ring, redone when the theme changes), so a white in *Icy* or *Cool* shows on the light theme and a near black on the dark. Every chip dot goes through it.
- **A class name is used for one thing.** The memory legend's 10 px keys were `.swatch`, the class of Create's colour buttons, and the later rule shrank those to 10 px. The legend keys are `.legend .key`. On touch, a colour's remove button is a 40 px clear box with the small circle drawn as its `::before`.

- **A tree's card is laid out in the order a person uses it**, top to bottom as it is read on a phone, and each rule of the memory is said once on it: that looks stay in Looks and what keeping means beside the stored list (a warning only for what is stored and not saved in Looks), with every control that keeps a look, and what clearing does above both ways of clearing. […]
- **A look's tag and line are worked out when shown, never stored** (`panel/captions.py`); `looks.json` holds a line only where somebody wrote one. The tag is always a style's name on Create, no two looks that draw differently share a line, a look that is another's twin says *Same as …*, and Create's whites are named as whites. `panel/old_lines.py` recognises the lines 0.1.18 and earlier stored, word for word, so nothing in it may change. […]
- **My looks is newest first** (`Looks._mine`, kept in that order by `save` and sorted once when read), on the page and in the integration's select; built-in looks keep their order. `uid_map` gives a movie to the first look that matches, so a person's own wins over a built-in one drawn alike, and the newest of theirs over an older.
- **Create says a look can be described to brAIn, only where brAIn is installed** (`state.brain`, from the Supervisor's list by BRUH Cooking's rule, asked at start and at most every ten minutes, never holding a request up).
- **A new look never takes a saved look's name**. […]
- **On a phone a whole row of looks, Edit included, is on the first screen of the Looks tab**, so the section buttons are one line that scrolls sideways and fades at the screen's edges (`.jumps`), and nothing new goes above the looks without that being looked at again. The line's end padding is as wide as the fade: change one and the other goes with it, or the last section stays faded.
- **On one column (under 900 px) Create's tree is pinned under the top bar**, at `min(30vh, 320px)`, so it stays in sight while the name and sliders below are changed, and **the Save row is pinned to the foot of the screen at every width** (`.save-row` sticky at `bottom: 0` inside the controls; Delete sits below it, unpinned, so the pinned row stays one line on a phone): `.stage-col` is `display: contents` there so the stage is a grid item of the whole editor (sticky inside its own column it had nowhere to stick), `--topbar-h` is the sticky top bar's measured height (it wraps on a phone), and the controls' `scroll-margin-top` keeps a focused field from landing under the tree. A sticky rule has to come after the base `.stage` rule, which sets `position: relative`.
- **A gradient surface with text on it carries its colour too**. The stage paints its night as a `radial-gradient`, and the Screens audit (like any reader of `background-color`) skips images and walks up to the page, so without a colour the stage note is measured against a page it never sits on. `.stage` ends its `background` with `var(--night)`. An error in the stage note is a sentence ("The preview could not be drawn."); the add-on's own error answer is shown as it is.

## Not tried on real lights

- **Not tried on real lights yet**, and a white-only set (`led_profile` AWW: amber, warm and cool white, three bytes a bulb) has not been seen at all: its card says colors will not match, and the bytes sent are the RGB ones. Everything was run against `tests/manual/twinkly_fake.py` (HTTP and UDP, RGB and RGBW, `--legacy`, `--capacity`), and the integration in a real Home Assistant against the panel and the fake. […]
