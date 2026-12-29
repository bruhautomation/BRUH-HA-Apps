# BRUH Cast

BRUH Cast specifics: the page engine, the two doors screens come in by, pairing, whose sign-in draws the pages, what a screen may open, the Echo Show's protocol, the integration, brAIn's tools, and what has not been tried on real devices.

Part of the project notes (see `CLAUDE.md` › *Where the notes are*). Read this file before changing anything under `bruh-cast/`; add a rule here, not in `CLAUDE.md`.

## Drawing a page

- **One Chromium, one tab per screen, each in a browser context of its own** (`panel/chrome.py`, over `--remote-debugging-pipe`, so no debugging port exists for a page to reach). It runs as the `cast` user with an environment of its own, because the panel's holds the Supervisor's token.
- **The screencast is only a bell.** `Page.startScreencast` sends frames at CSS size and ignores the device scale factor, so a screen with zoom or a dense display would be blurred. A frame means "something changed", and `view.py` then takes `Page.captureScreenshot` at the screen's real size. "Not attached to an active page" straight after a navigation is retried (`_film`).
- **Every page is asked for less motion** (`prefers-reduced-motion`, in `reshape`), because an animation here is a screenshot, a comparison and a JPEG per step. Morph's pulsing dots cost 1.5 cores at 55 pictures a second, and 0.01 with it. A page that ignores it is held to `CALM` once nobody has touched it for `LEFT_S`, but only while under `SMALL` of it moves: a camera must not be slowed.
- **`frames.py` sends what changed**, as pieces of a picture the device can place, and the whole picture first. `Differ.last` is also what `look` and the panel's thumbnails read, so neither takes another screenshot.
- **A finger's places are never queued** (`newest` in `view.py`). TECHO5 sends one for every report of its touchscreen and the page answers about 30 a second, so done in order a slow drag was 2.5 s behind. Each carries the time it came (`timestamp`), or the browser works out a flick's speed from when it got round to it.
- **A page under a moving finger is streamed another way** (`_gliding`): the browser's own JPEGs of the whole page, full size, passed on untouched unless the page is zoomed (`fit`: the browser never hands over more pixels than the page has). A screen that takes longer than `KEEPS_UP` for each gets half-size ones for `AGAIN_S`; TECHO5 draws those with each pixel as four, which is plainly blurry. The decode and the comparison cost about 30 ms a picture. It ends when nothing has been drawn for `GLIDE_S`, and the whole page follows sharp.
- **A screen that is behind is waited for** (`room`), and then gets the newest picture. A browser says `drew` after each. A TECHO5 device says nothing, so `Backlog` reads its receive window: a reader at 60 ms a picture was otherwise up to 10 s behind. A window that opened again is not announced, so after a full-size picture a device that had read it all looked behind and the page stopped for the whole wait: `room` sends it an empty `ALIVE` every 20 ms, whose answer carries the window. The wait still ends by itself.
- **A finger comes down between pictures, never during one** (`Tab.press` and `Tab.shot` in `chrome.py`). While Chromium takes a picture of a zoomed page, touch places are scaled differently, so the way a finger sets off is misread and a slider or sideways swipe never starts. No picture is begun until the finger has gone `SET_OFF`, or 0.3 s.
- **A device that says `"slide": 1` in its hello moves the page itself** (`slide.py`; the other half is TECHO5's `slide.go`, not in a release yet). It asks what is under a finger, slides the rows it has, and tells Cast where the page is; Cast sends JPEG strips of the rows ahead. Both sides must trim rows the same way (`Slide.kept`), strips must join the rows already there, and a still page wants the same on both sides and no strip more, or the two sides push each other out for ever.
- **The page is put elsewhere to draw rows, so a finger may not touch it then**: a tap or a down stops `prepare` and waits for `landed`, and rows are never fetched ahead while a finger is down on the page but has not set off. What stands still over the page (`over` in `page.js`) is hidden while rows are drawn, and `castSlideDone` puts it back, also when the screen goes mid-slide.
- **A clip in `Page.captureScreenshot` is counted from the corner of the document**, not of what is seen, so a page whose document scrolls needs `scrollX` and `scrollY` added. brAIn's dashboard scrolls inside an element and hides the mistake.
- **`page.js` runs in every page before its own code.** It keeps the tab on the panels a screen may show (`pushState`/`replaceState` checked against the list), hides the header from inside the shadow roots, opens links in place, and says when a text field has the keyboard.
- **What has the focus is looked at, not listened for.** Focus moving between two fields inside one shadow root fires no `focusin` outside it, so a page that already had focus never raised the keyboard. After a touch `look()` reads the deepest `activeElement` every 100 ms.
- **A password, a one-time code and a card number never leave the page**: the field says it is one and sends no value.

## Who may come in

- **The panel (8113) answers the ingress proxy and loopback.** A GET from the hassio network gets the page and `/api/state` without waiting codes, the key or any picture, for brAIn's screenshots. `/api/ha/` takes the token in `/config/.bruh_cast/api_token`. `tests/test_ingress_guard.py` holds it to this.
- **Port 9555 is the Echo Show's.** Noise `NNpsk0` with the screen key as the pre-shared key: nothing is read from a connection that did not prove it. The protocol's own constant strings are the device's and cannot be renamed.
- **Port 8112 is a browser's.** It sends a secret it made up; until that secret is let in it gets a six-digit code and nothing else. Only the secret's hash is kept (`/data/secrets/screens.json`). A socket from another site's page is refused by its `Origin`.
- **A code is read off the screen by a person, or it proves nothing.** `ha_summary` takes the codes out, so the integration and brAIn know a browser is asking and not its code.

## Whose dashboards

- **The integration makes a user** (`custom_components/bruh_cast/house.py`): not an administrator, `local_only`, no password. Its long-lived token goes to the add-on, a new one each time the add-on says it needs one, and the old one stops working. Removing the entry removes the user.
- **What a screen can show is what that user sees**: `get_panels` as them, so an admin-only dashboard is not offered and typing its path is refused. Custom panels are offered too: brAIn's sidebar panel shows a non-admin its Home tab only.
- **A dashboard made a moment ago is found**: a name nobody knows makes `panels(wanted)` ask again before it refuses.
- **A web page is kept on its own site**, may not be Home Assistant, and its address may hold no sign-in.

## Echo Shows running TECHO5

- **They are found through ESPHome's actions**, not on the network: a device with `esphome.<node>_dashboard_server` can show one. `connect_device` sends it the address and key with that action, puts its Dashboard select on Streamed and calls `dashboard_show`.
- **A device connects when it shows a dashboard**, so showing one on a device that is on its clock is `dashboard_show_view(path, "streamed")`, and the screen's own page is `dashboard_path`.
- **The sides of the screen are the device's**: a finger that moves from the first or last 40 of every 960 pixels leaves the dashboard or opens the drawer, and the page never hears of it; a tap there does reach it. So `page.js` sets `--morph-rail-inset` on a device, and with it set Morph's room rail opens with a tap, waits, and stands clear of the edge while it is open (`Scrub.wait`).
- **A device says how many pixels it has and not how dense they are**, and TECHO5's app on a tablet says up to 1920. `devices.density` lays the page out 1280 along the long side at most and draws it with every pixel.
- **With its screen off an Echo Show took the address and did not connect** until the screen came on (Echo Show 8 2nd gen, TECHO5 1.6.90), so `connect_device` says to wake it.
- **The device drops a connection that is silent for 15 s**; `ALIVE_S` sends a sign of life every 5. It draws a problem only as far as the first ": ".

## Room controls

- **The screen draws them, so no network is between a finger and its slider** (`controls/`, Go, no cgo). It is a TECHO5 add-on with the `panel` capability, installed from port 8112 (`/techo5/room-controls.json`); the image's first stage builds it for `arm` and `arm64`. `addon.json` is made per request, because it carries the address it was fetched from.
- **It asks Cast and never the device's own Home Assistant link**: `ha.read` and `ha.call` would need the entities listed in the manifest and their own consent. It connects to `/controls` on 8112 and is let in by its code. A request with an `Origin` is refused there: a page always sends one and this never does.
- **`rooms.py` is the gate.** A command is held to the plan of that screen's room, at the moment it comes. Locks and switches are there only when an administrator added them; `OPENS_THE_HOUSE` covers and locks that want a code cannot be added. `tests/test_cast_controls.py` holds it to this.
- **What a screen draws is a layout** (`layout.py` checks the YAML and compiles it, `layouts.py` keeps the files): `/config/bruh_cast/<area>.yaml`, or `standard()` in the same format where there is none. The device gets rectangles, names and press names; entity ids go out only for what may be moved. `controls/surface` draws the parts and knows nothing of rooms. `panel/layout_guide.md` is the format for people and brAIn: change it with `layout.py`.
- **A layout never widens what a screen may do.** `Rooms.may` is asked while it is compiled and again at every command: the plan, plus the room's own things in `OWN`; anything else has to be in `more` (**Also allowed**), which only the page can change. A lock goes only on `slide`, because a tap by accident must not open one.
- **A file that is wrong never empties a screen**: `of()` leaves out the parts it cannot make and says the first problem; a file that is not YAML is the standard layout. `tried()` is strict, so a save is refused instead.
- **Every change can be undone, also one made in an editor** (`_keep`, 30 a room in `/data/layouts`). `look()` stats the files once a second.
- **Pictures come from the drawing code itself** (`cmd/drawroom`, built for the image's own architecture), so a picture is what the device shows. It takes JSON on stdin and has no environment.
- **A device with a 0.1 program gets `shown()`**, the old message, and always the standard layout (`Session.old`).
- **TECHO5 takes plain http only from a private address**, checked on the address dialed. In a home on 11.0.0.x the program is served by the integration instead (`door.py`, `/api/bruh_cast/techo5/`) on the machine's `fd…` address, where Core listens and an app's published port does not.
- **Only a finger's newest place counts** (`Controls.asked`): one worker per entity takes the latest, waits for Core's answer, and at least `GAP`. The surface ignores what the house says about a control while a finger is on it and for a moment after, or the slider would jump back.
- **A room is what is found with what was chosen over it**, part by part. The page sends only the parts somebody changed, so the rest goes on being found.
- **Drawing repaints rectangles of a canvas that is always whole**; the plate and the parts are made once per look. Nothing is scaled at draw time, which is what keeps it sharp. A look takes long enough to build that it is made beside the one in use (`Building`).
- **The device kills a program that keeps the display 500 ms after `panel.state active:false`**, so `release` closes the screen before anything else.
- **`panel.take` is good for 5 s after a tap or a command**, and talking to the device takes the panel away. A press of `button.<device>_addon_room_controls_open` is a command, so Cast presses it when a voice turn took the screen (`_return`), and the program asks again until the talking is over. Not after an alarm or a call.
- **The card over the clock is for something to do** (a code, a problem), or for who asked (`card`): one that is always there was the first thing Ben wanted gone.
- **`first` opens the controls where the dashboard would come up** (`Controls.instead`). TECHO5 has no gesture an add-on can own, but it connects to 9555 only while its dashboard is up, so a connection is a finger's swipe unless `Hub.by_hand` says Cast asked for it. The button is pressed first and the dashboard hidden after, or it would be under the controls when they close and open them again. The device keeps a connection for 60 s after its page last drew, and a swipe in that time reuses it, so Cast never hears of that swipe. So `_hang_up` asks for a view and puts it away once the controls have the screen, which makes the device drop the connection (its `Show` with a path, then `ClearOverride`, both close the stream) and saves nothing on it. Closing it from here instead has the device connect again by itself, which looks like a swipe. Until then nothing is sent on it: a dashboard behind them would cost both machines. A touch on it means the page is up after all, and gets the dashboard.
- **The audio socket counts as something playing**, and the device turns music down while it is open. It is opened for a click and closed 1.5 s after the last one.
- **An app can give the panel too** (`screen/app.go`, lease kind `app`): rectangles of RGBA over an abstract socket, `P` to show, `V` back per frame, at most two on their way. `controls/android/addon.json` is what such an app packs.

## The integration and brAIn

- **Showing, going back, reloading and hiding are anybody's; the rest is an administrator's** (`_only_admin`). An automation has no person and may do all of it.
- **brAIn has five tools** (`ha-mcp-server/addon_tools.py`): `cast_status` reads; `cast_show`, `cast_setup` and `cast_layout` (whose `get` and `try` the gate lets through) are on `ANALYST_DENIED`, `GATED_MCP` (both copies) and `CONTRACT_REFUSED_TOOLS`; `cast_look` is a look through any camera on the screen and is refused wherever camera looks are governed. Voice has `cast_status` and `cast_show`.

## Not tried yet

- **Room controls 0.2.0 on a real device.** 0.1.0 runs on an Echo Show 8 2nd gen and drew its layout there; opening in the dashboard's place, the layouts and the framebuffer path have only run against TECHO5's own add-on server with a pretend display.
- Any Echo Show but one (an Echo Show 8 2nd gen showed a dashboard; touch on it is not confirmed), an `aarch64` machine, and more than three screens at once.
