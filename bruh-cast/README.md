# BRUH Cast

**📖 Full documentation: [bruhautomation.com/bruh-cast](https://www.bruhautomation.com/bruh-cast/)**

> ⚠️ **Experimental.**

**Your Home Assistant dashboards on any screen in the house.** An Echo Show
running TECHO5, a tablet, a TV or an old phone shows a dashboard and works by
touch. The page runs on your Home Assistant machine and the screen gets its
picture, so a screen too old or too small for Home Assistant's own page still
works.

- **Echo Shows running TECHO5**: found through Home Assistant and connected
  with one button. There is no key to copy and nothing to flash
- **Anything with a browser**: open one address, type the six-digit code it
  shows, and it is a screen
- **Every kind of dashboard**: Home Assistant's own, custom panels, and any
  web page you add
- **Room controls**: a room's lights, fan, blinds and scenes as sliders, a
  dial and keys that an Echo Show draws itself, with no streaming. Change the
  layout, or make controls of your own, by asking brAIn or in a file
- **A dashboard for a moment**: show the doorbell camera for 30 seconds, then
  the screen goes back to what it had
- **Home Assistant**: a dashboard picker for each screen, and actions for
  automations
- **brAIn**: with brAIn installed, *"show the cameras on the kitchen screen
  for a minute"*, *"add this tablet"* or *"does the bedroom screen look
  right?"*

## Install

1. In Home Assistant, open **Settings › Apps › Install app › ⋮ ›
   Repositories** and add `https://github.com/bruhautomation/BRUH-HA-Apps`.
2. Install **BRUH Cast** and select **Start**.
3. Restart Home Assistant once, then add **BRUH Cast** under **Settings ›
   Devices & services › Discovered**. Dashboards need this step.
4. Open **Cast** in the sidebar and select **Add a screen**.

It needs Home Assistant OS or Supervised 2024.8 or newer, on `amd64` or
`aarch64`. Chromecasts and Nest Hubs are not supported.

The reference also ships with the app as [DOCS.md](DOCS.md), on its Documentation tab.
