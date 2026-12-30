# BRUH Cast

BRUH Cast shows Home Assistant dashboards on other screens: an Echo Show
running TECHO5, a tablet, a TV, a computer or an old phone. It opens in the
sidebar as **Cast**, for administrators only.

The page runs in a browser inside the app, on your Home Assistant machine.
The screen gets the picture and sends back touches and typing.

## Before you start

- Restart Home Assistant once after the first start, so it finds the
  integration. Then add **BRUH Cast** under **Settings › Devices & services ›
  Discovered**. This gives the app the sign-in your dashboards are drawn with.
  Without it, a screen can only show web pages.
- Setting it up adds a Home Assistant user called **BRUH Cast**. It is not an
  administrator, has no password, and works on your local network only.
  Removing the integration removes the user.
- The pages use your machine's memory: about 450 MB for the first screen and
  110 MB for each one after it with a small dashboard, more with a heavy one.
  Up to 8 screens can be on at once.

## Add an Echo Show running TECHO5

The device must already be in Home Assistant (TECHO5 joins it through
ESPHome).

1. Wake the Echo Show, so its screen is on.
2. Open **Cast** and select **Add a screen**.
3. Find the device under **An Echo Show running TECHO5** and select
   **Connect**.

BRUH Cast gives the device this app's address and key through Home Assistant,
sets its **Dashboard** to **Streamed**, and shows a dashboard. Nothing is
typed on the device.

If the device is not in Home Assistant, open **Set one up by hand** for the
address and the key. Anybody with the key can see and use the dashboards.

## Add a tablet, phone, TV or computer

1. On the screen, open `http://<your Home Assistant address>:8112`. The exact
   address is in **Add a screen**.
2. It shows a six-digit code. In **Cast**, type that code and select **Let it
   in**.

The browser is remembered, so this is once per screen. A code lasts 15
minutes. The picture fits the window and follows it when you turn the tablet.

If the browser's data is cleared, or it is a private window, it asks for a new
code.

## Room controls on an Echo Show

Room controls are one room on one screen: a slider for each light, a dial for
the fan or speaker, blinds, and a key for each scene. The Show draws them
itself, so nothing is streamed.

1. Open the Show's TECHO5 setup page and go to **System › Add-ons › Install your
   own add-on**.
2. Give it the address under **Room controls › Put it on an Echo Show** in
   Cast, and select **Look at it**. Tick the box and install it.
3. Open **Room controls** on the Show. It shows a six-digit code. In **Cast**,
   check that it matches and select **Let it in**.

The Show starts with the room it is in, when Home Assistant knows it. If not,
select **Pick its room**.

On the screen:

- **Sliders** move from where they are, by as much as your finger does. Tap one
  to turn the light on or off, and drag sideways to make it warmer or cooler.
  **Room** moves the lights that are on together and keeps their balance. At
  the top it turns every light up full.
- **The dial** turns, and clicks at each step. Tap it for on or off.
- **The wide key** changes with the time of day: **Good morning**, **All off**,
  **Wind down** and **Bedtime**.
- Swipe down from the top of the screen to leave. It also goes back to the
  clock after 5 minutes without a touch. **Settings** changes that.

To open them, swipe in from the right of the Show's clock and pick **Room
controls** in the **Add-ons** tab. Two quicker ways are in **Settings**:

- **Open instead of the dashboard**: a swipe in from the left opens them, where
  it opened the Show's dashboard. The Show has to be one of your screens in
  Cast. A dashboard you or an automation put up from Home Assistant still shows.
- **Show a card on the clock**: a card along the bottom of the clock. Tap it.

When somebody talks to the Show, or it rings, it takes its screen back. After
talking, the controls open again by themselves. Turn that off in **Settings**.

To open them from an automation, press the button TECHO5 adds to the Show in
Home Assistant. Its entity ends in `room_controls_open`.

**Edit room** chooses what a room holds: up to 8 lights, 3 blinds, 4 scenes or
scripts, and one dial. A lock and up to 3 switches show in a room without
blinds, and only when you add them. A lock that needs a code cannot be added,
and neither can a garage door, a gate or a door. **Also allowed** is for what a
layout of your own may use besides: an alarm, cameras, or another room's things.

An update of BRUH Cast can bring a new version of the controls. The Show offers
it on its setup page, under **System › Add-ons**. Until then the old one works.
It draws the standard layout when yours uses something it does not know.

### Change how it looks

What the screen draws is a layout: what goes where, how big, in which colors,
on how many pages. Without one of your own, Cast makes it from the room.

With brAIn, ask for what you want: *"make the fan dial bigger"*, *"add a page
for the TV"*, *"start over with something minimal"*. brAIn tries it, looks at a
picture, and puts it on the screen. *"Undo that"* takes it back.

By hand, select **Layout** next to **Edit room**. It shows a picture of each
page. Under **Edit it as text**, change it, select **Show me** to see it, and
**Save**. **Undo** takes back the last change, up to 30 of them. **Standard
layout** goes back to the one Cast makes.

Your layout is the file `/config/bruh_cast/<room>.yaml`, so it is in your
backups and any editor can change it. A file with a mistake in it does not
leave the screen empty: what cannot be drawn is left out, and Cast says what is
wrong next to the screen.

```yaml
pages:
  - name: Room
    parts:
      - {kind: header, at: [58, 18, 1164, 92]}
      - {kind: dial, at: [60, 140, 600, 400], of: fan.bedroom, name: Fan}
      - {kind: fader, at: [760, 130, 160, 500], of: light.bedroom, name: Light}
      - {kind: key, at: [60, 620, 300, 130], name: TV, page: TV}
  - name: TV
    parts:
      - {kind: header, at: [58, 18, 1164, 92]}
      - {kind: key, at: [60, 140, 300, 130], name: Play, of: media_player.tv, do: play_pause}
      - {kind: key, at: [60, 620, 300, 130], name: Back, page: Room}
```

A page is 1280 wide and 800 high on every screen, and `at` is left, top, width
and height. The ready-made parts are `header`, `fader`, `dial`, `blind`,
`slide` (a lock or an alarm), `switches`, `key`, `whites` (color temperatures),
`thermostats`, `chart` and `cameras`. `bar:` puts tabs along the bottom of every
page. Around them go `box`, `circle`, `arc`,
`line`, `path`, `icon` and `text`, and from those you can make controls of your
own that are tapped, dragged or turned. The
[full list](https://github.com/bruhautomation/BRUH-HA-Apps/blob/main/bruh-cast/panel/layout_guide.md)
has every setting.

Cameras are pictures, about one a second, and not video. Cast asks for them only
while somebody has them on the screen, and keeps none.

A layout holds no web page and no Home Assistant card.

It decides how the screen looks, not what it may do. A layout can use its own
room's lights, fans, speakers and TVs, blinds, thermostats and scenes. For a
lock, a switch, a script, an alarm, a camera or another room's things, add them
under **Edit room › Also allowed** first. A key can lock a door or turn an alarm
on. Unlocking and turning off take a slide.

## Choose what a screen shows

- **Show something** puts a dashboard, one of its views or a web page on the
  screen, until you change it or for 1 minute to 1 hour.
  It never becomes the screen's usual page, also when Cast restarts meanwhile.
  To make it that, choose it in **Settings**.
- **Back to its dashboard** returns to the usual page.
- **Settings** has the page it always starts on, its name, whether the header
  is hidden, zoom (0.5 to 2.5), dark or light theme, and whether it goes back
  to its dashboard after 1 minute to 1 hour without a touch.
- **Remove screen** is in **Settings** too. A browser screen has to show a new
  code to come back.

A dashboard marked for administrators only is not in the list, because the
**BRUH Cast** user is not one. To show it, turn off **Admin only** in that
dashboard's settings in Home Assistant.

Some dashboards and video players can fill the whole screen with one thing. Cast
then puts an **✕** in the top right corner of the screen. Tap it to leave full
screen. **Show something**, **Back to its dashboard** and the return after a
time without a touch leave full screen too.

## Web pages

Add a page that is not Home Assistant's under **Web pages**: a name, an
address, and how often it reloads. A screen stays on that page's own site: a
link to another site does nothing.

Do not add a page that needs you to sign in. Everybody at a screen shares one
sign-in, and it is forgotten when the page closes.

## Home Assistant

Each screen is a device with:

- a **Dashboard** select: what it shows, and choosing one shows it
- a **Connected** sensor
- **Back to its dashboard** and **Reload** buttons

And these actions. Each answers with a sentence, and fails with the reason
when it cannot do what was asked.

| Action | What it does |
| --- | --- |
| `bruh_cast.show` | Put `target` on `screen`. With `seconds` it goes back by itself |
| `bruh_cast.go_home` | Back to the screen's own dashboard |
| `bruh_cast.reload` | Load the page again |
| `bruh_cast.hide` | Close the dashboard on an Echo Show, which goes back to its own clock |
| `bruh_cast.set_screen` | Change `name`, `home`, `kiosk`, `zoom`, `theme` or `return_minutes` |
| `bruh_cast.approve_screen` | Let in the browser that shows `code` |
| `bruh_cast.connect_device` | Connect a TECHO5 device by name |
| `bruh_cast.remove_screen` | Forget a screen |
| `bruh_cast.set_page`, `remove_page` | Add, change or remove a web page |
| `bruh_cast.room_layout` | Read, try, save, change or undo how a room's controls look |
| `bruh_cast.get_status` | Every screen and what it shows, and every page |
| `bruh_cast.look` | What a screen shows now, as a picture |

`target` is a dashboard's name, a view as `Dashboard / View`, a path such as
`/lovelace/cameras`, or a web page's name. From `set_screen` on, and for
`get_status` and `look`, a person has to be an administrator.

```yaml
# The front door on the kitchen screen for 30 seconds.
- alias: Doorbell on the kitchen screen
  triggers:
    - trigger: state
      entity_id: binary_sensor.front_door_bell
      to: "on"
  actions:
    - action: bruh_cast.show
      data:
        screen: Kitchen
        target: Overview / Cameras
        seconds: 30
```

## brAIn

With brAIn installed you can ask: *"show the cameras on the kitchen screen for
a minute"*, *"put the kitchen screen back"*, *"make Garden the dashboard the
bedroom Show always shows"*, *"let in the tablet, its code is 123 456"*. brAIn
can also change how room controls look, and look at a screen, for *"does that look right?"* after it changed a
dashboard.

A voice agent set to **Voice assistant** can show a page, reload it and put
the usual one back. Adding a screen, its settings, a layout and looking at one
are asked for in the chat. A code is only ever on the screen itself: brAIn cannot see it
and has to be told.

## Options

- **Home Assistant integration**: deploy the companion integration (on by
  default).
- **Keep dashboards ready**: how many minutes a dashboard stays open after its
  screen goes away, so it is there at once when the screen returns (10 by
  default, 0 to close it right away).
- **Log level**: how much the app writes to its log.

Under **Network** are its two ports: 9555 for Echo Shows and 8112 for
browsers. Clear a port to close that way in.

## What a screen can do

A screen you add is like a tablet left signed in: anybody who touches it can
use what its dashboards control. It cannot open Home Assistant's settings, an
administrators' page, or anything that is not in the list.

Room controls reach the things in their own room and nothing else, and Cast
checks every touch against that room's list. A camera you allow there can be
seen by anybody at that screen.

Port 8112 is plain HTTP. Keep it on your home network and do not forward it
from the internet. An Echo Show's connection is encrypted.

Screens and their keys are not in backups. After a restore, add the screens
again.

## Troubleshooting

- **A screen's entities are unavailable for a moment.** That is Cast restarting,
  as it does for an update. Home Assistant writes an error to its log only when
  Cast has not answered for three minutes.
- **Home Assistant logs "Unauthorized" for the BRUH Cast user.** Something on the
  dashboard asked for what only an administrator may have. Home Assistant's own
  **Shortcut** card does when it points at an app: it logs one line each time the
  view opens. Point it at a dashboard instead, or leave it
  off the dashboards your screens show.
- **The Show refuses the address of the room controls**, with *plain http is only
  for addresses on your own network*. Your home uses addresses that belong to
  the internet, such as 11.0.0.x. Update Cast to 0.3.0, restart Home Assistant
  once, and use the address Cast shows then. It needs IPv6 on your network.
- **A screen says Cast has no sign-in.** Add the **BRUH Cast** integration, or
  reload it under **Settings › Devices & services**.
- **The Echo Show does not connect.** Wake its screen and connect it again: with
  the screen off it may not answer. It also has to reach port 9555 on your Home
  Assistant machine. Check that port under the app's **Configuration ›
  Network**, and that the two are on the same network.
- **The Echo Show is not in the list.** It has to be on and set up under
  **ESPHome** in Home Assistant, from a TECHO5 version that can show dashboards.
- **There is no sound.** BRUH Cast sends pictures, not sound. Video does not
  play smoothly.
- **A swipe at the edge of an Echo Show does something else.** The Show keeps the
  sides and the top of its screen for itself: from the left it goes back to its
  clock, from the right it opens its drawer, and from the top its settings. Start
  a swipe about a finger's width in.
- **Animations are missing.** Cast asks pages for less motion, because every step
  of an animation is a picture your machine has to draw.
- **It is slow.** Pages are drawn by the processor. Close screens you do not
  use, and prefer a dashboard with fewer moving cards.

## What is not tested yet

Room controls run on an Echo Show 8 (2nd generation). Cameras, thermostats and
charts have run on a simulated device only.

It has been connected to one Echo Show, an Echo Show 8 (2nd generation) running
TECHO5 1.6.90. Other models have not been tried. If something does not work on
yours, open an issue with the model and its TECHO5 version.
