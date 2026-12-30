# BRUH HA Apps

Home Assistant add-on repository by [BRUH Automation](https://bruhautomation.com).

[![Add repository to my Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fbruhautomation%2FBRUH-HA-Apps)

Full documentation for every add-on lives at **[bruhautomation.com](https://www.bruhautomation.com/apps/)**.

## Add-ons

### [brAIn](brain/)

**Your house already has nerves. Now give it a brAIn.** Claude plus a suite of new tools hands it the keys. Stop programming your house — let it think.

A Home Assistant add-on that runs Claude Code and a suite of tools inside HA, which builds a permanent memory of your house. It sees the whole system — every entity, device, area, floor, dashboard, helper and automation — and it can change any of it. Explain a broken automation. Fix it. Write a new one. Remember why, next time.

That memory isn't a black box: open it, read it, edit it, correct it. An insights panel shows what it knows about your house and what it's done there — in the sidebar, or embedded straight into your dashboards. Reach it as your conversation agent, through a full-featured chat interface, or from native Claude Code; your automations can call it too, which means your house can ask for help before you notice anything's wrong.

Most of what it eventually tells you is **measured** rather than guessed — when the house gets up, what a reading normally is at this hour of this week, how fast each room loses heat, what you keep doing by hand — worked out overnight from what Home Assistant already records, with no Claude run at all. Every one of those has a floor under it, so a new install is quiet for a while; the **Knowledge** tab is what says which measurement is waiting on what, and roughly when. And when something does go wrong, brAIn writes the evidence down by itself: one redacted text file per problem, where you can read it and paste it.

Since 4.0 it includes **Morph**, which was an add-on of its own: a dashboard that moves to make room for whatever you look at and that you change by saying what you want, on brAIn's **Morph UI** tab. ⚙ › Features switches it on, along with Personality (brAIn takes the name you give it, everywhere), the Learning loop (brAIn improves itself here; what it learns stays in your house) and the Development loop (its own faults, redacted, to your private repository so its code is fixed upstream).

One install, one sidebar panel, one login. **Runs on the Claude Pro or Max subscription — or your own API key**.

📖 **[bruhautomation.com/brain](https://www.bruhautomation.com/brain/)** · [add-on README](brain/)

### [BRUH Minecraft](bruh-minecraft-server/)

Rock-solid Minecraft **Java Edition** server add-on with an ingress management panel, git-based world version control, RCON, and a first-class HA integration:

- **Any flavour** - Paper, Purpur, Folia, Vanilla, Fabric, or Forge, `LATEST` / `SNAPSHOT` / explicit versions resolved from upstream APIs
- **Ingress panel** - dashboard, live console, player management, editable `server.properties`, plugin installer, backup browser
- **Git-based world version control** - every snapshot committed; one-click restore
- **Deep HA integration** - 20 sensors, 2 binary sensors, 4 buttons and 51 services; config-flow + discovery
- **Aikar-tuned JVM** on Java 25, crash auto-restart, graceful shutdown
- **Add-on browser** - plugins, data packs, resource packs and server-side mods from Modrinth, checked against their published SHA-512; they run on the server, so iPads get them too
- **Bedrock cross-play** - iPads, phones and consoles join the same world through Geyser and Floodgate
- **A companion** (optional, with brAIn) - it plays along in the world, builds, and answers in the game

📖 **[bruhautomation.com/bruh-minecraft](https://www.bruhautomation.com/bruh-minecraft/)** · [add-on README](bruh-minecraft-server/)

### [BRUH BRight](bright/)

> ⚠️ **Experimental.** Works, and is still settling — expect rough edges.

**Your music, your lights, actually in time.** Point BRight at a folder of
music and it analyzes every track once — tempo and beat grid, song sections
and drops, synced lyrics — then compiles a light show for *your* lights ahead
of time. Say "start party mode" and the music plays while LIFX bulbs and
switch-driven party lights run the show in sync.

- **LIFX over the LAN, not through service calls** — beat-locked effects are
  pushed *onto* the bulbs as LIFX waveforms, so the network only carries
  scene changes and hits
- **The speaker's delay is measured, not guessed** — a click track, your
  phone's microphone, and a cross-correlation, per media player
- **Everything expensive happens before the party** — at show time the engine
  is a clock and a cue list
- **A light map with roles** — candles glow and never strobe, lamps and
  downlights carry the beat, strips carry sweeps, party lights and lasers are
  saved for the moments that earn them
- **Two directors** — a built-in algorithmic choreographer that always
  compiles, and Claude (through brAIn, when it is installed) when you want a
  show designed rather than derived

📖 **[bruhautomation.com/bright](https://www.bruhautomation.com/bright/)** · [add-on README](bright/)

### [BRUH Print](bruh-print/)

**Type a word, get a label.** Plug a DYMO LabelWriter into your Home
Assistant box over USB and print to it from the sidebar, from a dashboard, or
from an automation.

- **A real designer** — text, Code 128 barcodes, QR codes, boxes, rules and
  images, dragged and resized on the label itself, in millimetres
- **Type it and print it** — every way of breaking your words across lines is
  rendered and the biggest wins, so you only say the words
- **Templates** — write `{{sample}}` anywhere and it becomes a box to fill in,
  in the panel, in the card, and in `bruh_print.print_template`
- **It knows what is in the printer** — which stock is in which roll, checked
  before every print, because a LabelWriter cannot tell you itself and a
  2.25″ label on a 0.56″ roll prints across the liner once per copy
- **Twin Turbo roll selection**, and no roll control at all on a printer that
  has one
- **No CUPS, no drivers** — it speaks the LabelWriter's raster protocol
  directly over USB
- **A Lovelace card** with a text mode, a template mode and one-press buttons

📖 **[bruhautomation.com/bruh-print](https://www.bruhautomation.com/bruh-print/)** · [add-on README](bruh-print/)

### [BRUH Bambu Studio](bruh-bambu-studio/)

**Slice and print on your Bambu Lab printers from Home Assistant.** Bambu
Studio itself, in the sidebar, and every printer on your LAN under Home
Assistant's control.

- **The real slicer** — Bambu Lab's own Bambu Studio, downloaded on first
  start and run on a virtual screen you use from the sidebar
- **Live printer status** — state, progress, time left, temperatures, speed
  and AMS trays, as sensors per printer
- **Print from anywhere** — drop a project or model into `/share/bambu` and
  print it; unsliced projects are sliced first by Bambu Studio's own command
  line, uploaded and started
- **Full control** — pause, resume, stop, speed, chamber light, temperatures
  and G-code, on the panel and as `bruh_bambu.*` services
- **Design parts with brAIn** (optional) — describe a part, shape it in
  conversation, watch it in a 3D view with measuring, keep every version, and
  say *print it*: brAIn picks the printer, a tray per colour and the settings
- **brAIn runs it** — "how long is left on the print?", "pause the printer",
  "print the benchy on the X1C"
- **Printer cards** for Lovelace and Morph
- **amd64 only** — Bambu Lab publishes Bambu Studio for Linux on x86-64 only

📖 **[bruhautomation.com/bruh-bambu-studio](https://www.bruhautomation.com/bruh-bambu-studio/)** · [add-on README](bruh-bambu-studio/)

### [BRUH Garden](bruh-garden/)

**A spray decision engine for a home orchard and garden.** Crops and their
growth stage, the weather and what it means for spraying, pre-harvest
intervals, a treatment reference built from the labels, your stock, a
tank-mix planner, and harvests — in the sidebar.

- **Your data stays in Home Assistant** — one SQLite file in the add-on, in
  every backup, no database server
- **Forecasts for your house** — Home Assistant's own location and time zone
- **Sensors and services** — this year's harvest and its value, the last
  spray, queued sprays, crops not to harvest yet, treatments running low;
  log a harvest or mark a queued spray done from an automation
- **Harvest, spray and stock cards** for Lovelace and Morph

📖 **[bruhautomation.com/bruh-garden](https://www.bruhautomation.com/bruh-garden/)** · [add-on README](bruh-garden/)

### [BRUH Task Manager](bruh-task-manager/)

**What is using your Home Assistant machine, and a way to stop it.** Task
Manager for Home Assistant OS, in the sidebar.

- **Every app** — CPU, memory, network and disk for each app, Home Assistant,
  the Supervisor and its plugins, with Restart, Stop and Start that say what
  they will cost before you press them
- **Every process, if you choose** — Level 2 is off by default; switch it on
  and turn the add-on's Protection mode off, and every process on the machine
  is listed under the app it belongs to
- **End process, carefully** — a separate switch, only for processes inside
  apps, never Home Assistant or the operating system; it asks first and
  offers Force end only if asking did not work
- **Runaway apps** — an app pinned above a CPU threshold for too long is
  marked, and a Home Assistant sensor turns on for your automations

📖 **[bruhautomation.com/bruh-task-manager](https://www.bruhautomation.com/bruh-task-manager/)** · [add-on README](bruh-task-manager/)

### [BRUH Cooking](bruh-cooking/)

> **Requires brAIn.**

**Your sous vide and your oven, driven by brAIn.** Breville+ and Sage cooking
appliances (the ChefSteps Joule, the Joule Turbo and the Joule Oven Air Fryer
Pro) in Home Assistant, over the same cloud as the Breville+ Cooking app.

- **Ask brAIn** — *"Heat the Joule for a medium-rare steak"*, *"How long is
  left on the oven?"*, *"Stop the sous vide"*, in chat or by voice
- **Every appliance as a device** — status, temperature, time left, preheat,
  the Cook switch, Continue, and the oven's mode, convection, level and door
- **A sidebar panel** that draws each appliance as it is, with every control,
  a temperature chart and presets
- Built from [kedube/ha-breville-cooking](https://github.com/kedube/ha-breville-cooking),
  GPL-3.0

📖 **[bruhautomation.com/bruh-cooking](https://www.bruhautomation.com/bruh-cooking/)** · [add-on README](bruh-cooking/)

### [BRUH Browser](bruh-browser/)

> **Requires brAIn. amd64 only.**

**brAIn's hands on the web.** A real Google Chrome with Anthropic's Claude in
Chrome extension, in the sidebar, so brAIn can run errands on websites for
you — *"add my usual order plus oat milk"* builds your grocery cart.

- **It never buys without you** — it builds the cart and stops on the review
  page; brAIn reads you every item and the total, and a purchase is a second
  errand you approve
- **Watch it, or step in** — the live browser is on the page; when a site
  wants a login or a CAPTCHA, the errand waits for you and carries on
- **Needs a paid Claude plan** and two one-time sign-ins with the same Claude
  account; it does nothing on its own

📖 **[bruhautomation.com/bruh-browser](https://www.bruhautomation.com/bruh-browser/)** · [add-on README](bruh-browser/)

### [BRUH Twinkly](bruh-twinkly/)

**Calm, beautiful looks for your Twinkly tree.** Twinkly's own effects are
fast and loud; these are slow and easy on the eyes, and they are written
into the lights' own memory, so they keep playing with Home Assistant off.

- **Forty looks ready to use**: warm and cool whites, white with gentle
  sparkles, classic colors, a vintage set (C9s, bubble lights, mercury
  glass), candlelight, snowfall, gold stars, northern lights and more
- **Make your own** with Style, Colors, Speed, Strength and How many bulbs,
  previewed on a 3D tree and then on your real lights
- **Color Twinklys of every shape**: trees, strings, curtains and icicles,
  RGB and RGBW, found on your network for you
- **Home Assistant and brAIn**: a light and a look picker per set of lights,
  services for automations, and *"make the tree a slow warm twinkle"* with
  brAIn

📖 **[bruhautomation.com/bruh-twinkly](https://www.bruhautomation.com/bruh-twinkly/)** · [add-on README](bruh-twinkly/)

### [BRUH Cast](bruh-cast/)

**Your dashboards on any screen in the house.** An Echo Show running TECHO5,
a tablet, a TV or an old phone shows a Home Assistant dashboard and works by
touch, with nothing to install on it.

- **Echo Shows running TECHO5**: found through Home Assistant and connected
  with one button, no key to copy
- **Anything with a browser**: open one address, type the six-digit code it
  shows, and it is a screen
- **Every kind of dashboard**: Home Assistant's own, custom panels, and any
  web page you add
- **brAIn runs it**: *"show the cameras on the kitchen screen for a minute"*,
  *"add this tablet"*, *"what is the bedroom Show showing?"*
- **Automations**: a dashboard picker per screen, and services such as
  `bruh_cast.show` with a time to go back

📖 **[bruhautomation.com/bruh-cast](https://www.bruhautomation.com/bruh-cast/)** · [add-on README](bruh-cast/)

### [BRUH Books](bruh-books/)

**The family's bookshelf, on every tablet in the house.** Put the books you
make in it and read them at `http://<your Home Assistant>:8109`. Nothing
leaves your home network.

- **Video storybooks that wait for you**: a read-aloud video plays one page,
  stops, and waits for **Turn the page**; the app finds the page turns itself
- **Picture books with paper pages** from a PDF, and **a novel reader** for
  EPUB and Markdown with paper, sepia and night themes
- **Hold a word to hear it**, swipes, and a kids' shelf that hides the
  grown-ups' books
- **Like an app**: add it to a tablet's Home Screen and it opens full screen

📖 **[bruhautomation.com/bruh-books](https://www.bruhautomation.com/bruh-books/)** · [add-on README](bruh-books/)

### [BRUH Boxes](boxes/)

**Every project around your house, in one list you can see the end of.** A box
is one thing to do: fix the tap, build the shed, buy the paint. Give it a date,
the hours it should take and what it should cost, and Boxes adds up what is
left.

- **A list that starts with what matters**: overdue, today, the next 7 days.
  Group it by label, room or person, or see it as a calendar and totals
- **Add in one line**: *"Paint the fence Saturday $40 3h #yard"*, and change
  many boxes at once
- **Active boxes** with a progress slider, steps to tick, notes and repeats
- **A morning reminder** on your phone of what is due and overdue
- **Undo for everything**, and a History that says who changed what
- **Home Assistant and brAIn**: a to-do list, a calendar, sensors, actions and
  dashboard cards, and *"how much is left to spend on the yard?"* with brAIn
- **Kept at home**: one database inside Home Assistant, in its backups, with
  import and export to CSV and JSON

📖 **[bruhautomation.com/boxes](https://www.bruhautomation.com/boxes/)** · [app README](boxes/)

### [BRUH Photos](bruh-photos/)

**A shared album, in Home Assistant's media folder.** Paste the link to a
Google Photos or iCloud shared album. Its photos are copied to a folder in
Media and kept up to date.

- **No sign-in**: the album's link is all it needs, no API key and no account
- **Kept in step**: new photos come in every hour, every 6 hours or once a
  day, and photos taken out of the album go here too, or stay, as you choose
- **As big as you need**: as shared, up to 4K or up to HD, all of them or the
  newest 50 to 1,000, with or without videos
- **Careful with your files**: it touches only the files it saved, and what
  it removes waits 30 days
- **Automations**: a photo count, the last sync, a problem sensor and a Sync
  now button for each album

📖 **[bruhautomation.com/bruh-photos](https://www.bruhautomation.com/bruh-photos/)** · [app README](bruh-photos/)

## Installation

Click the badge above, or add this repository URL to your Home Assistant add-on store (**Settings → Add-ons → Add-on Store → ⋮ → Repositories**):

```
https://github.com/bruhautomation/BRUH-HA-Apps
```

## Community

[**Discussions**](https://github.com/bruhautomation/BRUH-HA-Apps/discussions) is where questions, ideas and setups go:

- [**Q&A**](https://github.com/bruhautomation/BRUH-HA-Apps/discussions/categories/q-a) — stuck on install, config or a prompt? Ask here.
- [**Ideas**](https://github.com/bruhautomation/BRUH-HA-Apps/discussions/categories/ideas) — propose a feature; the ones people want become roadmap issues.
- [**Show and tell**](https://github.com/bruhautomation/BRUH-HA-Apps/discussions/categories/show-and-tell) — automations brAIn wrote, dashboards, server setups.
- [**Announcements**](https://github.com/bruhautomation/BRUH-HA-Apps/discussions/categories/announcements) — releases and breaking changes.

[Issues](https://github.com/bruhautomation/BRUH-HA-Apps/issues) are for reproducible bugs and accepted work.

## Disclaimer

BRUH Automation and these add-ons are independent projects, **not affiliated with, endorsed by, or sponsored by Anthropic, Home Assistant / Nabu Casa, Mojang, Microsoft, Bambu Lab, Breville, Twinkly, Amazon, Google, Apple, or any other company named here**. "Claude" and "Claude Code" are trademarks of Anthropic, PBC; "Minecraft" is a trademark of Mojang Synergies AB; "Home Assistant" is a trademark of the Open Home Foundation; "LIFX" is a trademark of LIFX Pty Ltd, and BRight speaks the published LIFX LAN protocol without being affiliated with or endorsed by them; "DYMO" and "LabelWriter" are trademarks of Newell Brands, and BRUH Print speaks the published LabelWriter raster protocol without being affiliated with or endorsed by them; "Bambu Lab" and "Bambu Studio", "Breville", "Sage" and "Joule", "Twinkly", "Google Chrome" and "Google Photos", and "iCloud" are trademarks of their owners. The brAIn add-on runs the official Claude Code CLI under **your own** Anthropic account — your use of Claude through it is governed by [Anthropic's terms](https://www.anthropic.com/legal/consumer-terms). The BRUH Minecraft add-on downloads server software from official upstream sources at runtime and requires you to accept the [Minecraft EULA](https://www.minecraft.net/eula) yourself.

## Credits

brAIn's web terminal began as
[Claude Terminal](https://github.com/heytcass/home-assistant-addons) by Tom
Cassady — that add-on is what showed Claude Code could live inside Home
Assistant behind ingress at all. BRUH Terminal was built on it, and brAIn is
what BRUH Terminal grew into.

BRUH Power Tools is adapted from [Spook](https://github.com/frenck/spook) by
Franck Nijhof (MIT).

## License

[MIT](LICENSE)
